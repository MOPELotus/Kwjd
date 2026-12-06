# 无头案 S03E20–E21 字幕

使用独立数据根，不往济公传 input/output 或审校进度写入。上传端继续使用 upload_ocr_inputs.py 的 --remote-root；新根的 repo 指向共享源码，input/output/ocr 保持独立。

本地私人 .kwjd/subtitle-review-project.json 声明 project 为 wutou-s03、episodes 为 ["S03E20", "S03E21"]，对应 config/ocr/wutou-s03.json。取图、疑难音频、审校决策和完成校验读取这个范围；未声明的旧根仍只接受济公传范围。没有更改生产队列或启动旧字幕监督器。

原片及 transfer.json 到货后核对实际 SHA，先实际查看字幕区域，再运行同版本 VideOCR GPU 有界样片。OCR 配置初始不准入；只有真实样片检查后才准入草稿识别。OCR 输出不是定版。逐句对源画面核对，清晰句一张可读图，检查一次时间轴，对具体异常补图或原音复核，保留空格、不造标点。真实完成且无未解决项才封存 SRT；不复用济公传完成标记。
