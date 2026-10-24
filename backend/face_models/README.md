# YuNet / SFace 模型

来源：[OpenCV Zoo](https://github.com/opencv/opencv_zoo)。下载命令（backend 目录）：`../.venv/Scripts/python.exe -m app.utils.download_face_models`。权重不提交 Git；下载器按 SHA256 锁定内容，文件变动时拒绝使用。

| 文件 | 字节数 | SHA256 | 许可文件 |
|---|---|---|---|
| face_detection_yunet_2023mar.onnx | 232589 | 8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4 | YUNET_LICENSE（MIT） |
| face_recognition_sface_2021dec.onnx | 38696353 | 0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79 | SFACE_LICENSE（Apache 2.0） |

模型目录不保存用户照片或特征；用户特征只在数据库 `user_face`。完整使用方法与局限见 `docs/人脸识别使用说明.md`。
