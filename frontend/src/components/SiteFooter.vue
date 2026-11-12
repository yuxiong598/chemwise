<template>
  <footer class="site-footer">
    <a href="https://beian.miit.gov.cn/" target="_blank" rel="noopener noreferrer">
      冀ICP备2026049112号-1
    </a>
    <a
      href="https://beian.mps.gov.cn/#/query/webSearch?code=13042902001192"
      target="_blank"
      rel="noopener noreferrer"
    >
      <img src="@/assets/public-security-beian.png" alt="" width="20" height="22" />
      <span>冀公网安备13042902001192号</span>
    </a>
  </footer>
</template>

<style scoped>
.site-footer {
  display: flex;
  align-items: center;
  justify-content: center;
  flex-wrap: wrap;
  gap: 8px 20px;
  flex-shrink: 0;
  box-sizing: border-box;
  width: 100%;
  padding: 12px 16px;
  text-align: center;
  font-size: 13px;
  line-height: 20px;
}

.site-footer a {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  white-space: nowrap;
  color: #606266;
  text-decoration: none;
}

.site-footer img {
  display: block;
  object-fit: contain;
}

.site-footer a:hover,
.site-footer a:focus-visible {
  color: #409eff;
  text-decoration: underline;
}
</style>
