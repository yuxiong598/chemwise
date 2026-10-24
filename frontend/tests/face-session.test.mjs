import assert from 'node:assert/strict'
import { readFileSync, writeFileSync, unlinkSync } from 'node:fs'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { after, test } from 'node:test'
import { createPinia, setActivePinia } from 'pinia'

const runtimes = {}
for (const [key, source] of Object.entries({ store: '../src/store/user.js', router: '../src/router/index.js', request: '../src/utils/request.js' })) {
  const path = fileURLToPath(new URL(`.face-${key}-${process.pid}.mjs`, import.meta.url))
  let script = readFileSync(new URL(source, import.meta.url), 'utf8')
  script = script.replace(/^import\s+\{([^}]+)\}\s+from\s+['"]([^'"]+)['"];?/gm, (original, names, specifier) => {
    if (specifier.startsWith('@/') || specifier === 'element-plus' || (key === 'router' && specifier === 'vue-router')) return `const {${names.replace(/\s+as\s+/g, ': ')}} = globalThis.__sessionMocks[${JSON.stringify(specifier)}]`
    return original
  }).replace(/^import MainLayout from .*$/m, 'const MainLayout = {}')
    .replace(/^import axios from .*$/m, 'const axios = globalThis.__sessionMocks.axios')
    .replace(/^import router from .*$/m, 'const router = globalThis.__sessionMocks.requestRouter')
  writeFileSync(path, script); runtimes[key] = path; after(() => unlinkSync(path))
}
let count = 0
async function fixture(t) {
  let token = '', guard, rejectResponse, session = { user: { id: 1, role: 'admin' }, face_verified: false, login_method: 'password' }
  const redirects = []
  const oldDocument = globalThis.document
  globalThis.document = { title: '' }
  globalThis.__sessionMocks = {
    '@/api/auth': { login: async () => ({ ...session, face_verified: false, access_token: 'password-token' }), getSession: async () => session },
    '@/utils/auth': { getToken: () => token, setToken: (value) => { token = value }, removeToken: () => { token = '' } },
    'element-plus': { ElMessage: { warning() {}, error() {} } },
    axios: { create: () => ({ interceptors: { request: { use() {} }, response: { use: (_success, failure) => { rejectResponse = failure } } } }) },
    requestRouter: { currentRoute: { value: { fullPath: '/outbound' } }, replace: (path) => { redirects.push(path); return Promise.resolve() } },
    'vue-router': { createWebHistory: () => ({}), createRouter: (options) => ({ options, beforeEach: (callback) => { guard = callback } }) }
  }
  setActivePinia(createPinia())
  const module = await import(pathToFileURL(runtimes.store).href + `?case=${++count}`)
  let store = module.useUserStore()
  globalThis.__sessionMocks['@/store/user'] = { useUserStore: () => store }
  await import(pathToFileURL(runtimes.router).href + `?case=${count}`)
  await import(pathToFileURL(runtimes.request).href + `?case=${count}`)
  t.after(() => { delete globalThis.__sessionMocks; globalThis.document = oldDocument })
  const route = { name: 'Outbound', path: '/outbound', fullPath: '/outbound', meta: {}, matched: [] }
  return { get store() { return store }, guard: (to = route) => guard(to), route, rejectResponse: (error) => rejectResponse(error), redirects,
    setSession: (value) => { session = value },
    refresh: () => { setActivePinia(createPinia()); store = module.useUserStore(); return store },
    token: () => token }
}

test('密码登录先拦截出入库，首页验证后放行，刷新能恢复后端验证状态', async (t) => {
  const f = await fixture(t)
  await f.store.login('admin', 'password')
  assert.equal(f.store.faceVerified, false)
  assert.deepEqual(await f.guard(), { path: '/dashboard', query: { verify: '1' } })
  const verified = { user: { id: 1, role: 'admin' }, face_verified: true, login_method: 'password' }
  f.store.acceptSession({ ...verified, access_token: 'verified-token' }); f.setSession(verified)
  assert.equal(await f.guard(), true)
  f.refresh(); assert.equal(f.store.faceVerified, false)
  assert.equal(await f.guard(), true); assert.equal(f.store.faceVerified, true)
})

test('刷脸登录免首页重复验证，注销和重新密码登录不会沿用验证状态', async (t) => {
  const f = await fixture(t), verified = { user: { id: 2, role: 'student' }, face_verified: true, login_method: 'face' }
  f.store.acceptSession({ ...verified, access_token: 'face-token' }); f.setSession(verified)
  assert.equal(await f.guard(), true); assert.equal(f.store.loginMethod, 'face')
  f.store.logout(); assert.equal(f.token(), ''); assert.equal(f.store.faceVerified, false)
  assert.equal((await f.guard()).path, '/login')
  f.setSession({ ...verified, face_verified: false, login_method: 'password' })
  await f.store.login('student', 'password'); assert.equal(f.store.faceVerified, false)
  assert.equal((await f.guard()).path, '/dashboard')
})

test('模板失效时以后端状态重新拦截，学生刷脸后也不能进入管理员入库页面', async (t) => {
  const f = await fixture(t)
  f.store.acceptSession({ user: { id: 2, role: 'student' }, face_verified: true, access_token: 'old-token' })
  f.setSession({ user: { id: 2, role: 'student' }, face_verified: false })
  assert.equal((await f.guard()).path, '/dashboard'); assert.equal(f.store.faceVerified, false)
  assert.equal((await f.guard({ ...f.route, name: 'Inbound', path: '/inbound', matched: [{ meta: { adminOnly: true } }] })).path, '/dashboard')
})

test('旧请求的401不注销新账号，当前凭证的人脸拦截会引导首页重新验证', async (t) => {
  const f = await fixture(t)
  f.store.acceptSession({ user: { id: 2, role: 'student' }, face_verified: true, access_token: 'new-account' })
  await assert.rejects(f.rejectResponse({ config: { url: '/users/me', headers: { Authorization: 'Bearer old-account' } }, response: { status: 401 } }))
  assert.equal(f.token(), 'new-account'); assert.equal(f.store.faceVerified, true); assert.equal(f.redirects.length, 0)
  await assert.rejects(f.rejectResponse({ config: { url: '/stock/out', headers: { Authorization: 'Bearer new-account' } }, response: { status: 403, data: { detail: '请到首页验证' }, headers: { 'x-face-verification': 'required' } } }))
  assert.equal(f.store.faceVerified, false); assert.equal(f.redirects[0].path, '/dashboard')
})
