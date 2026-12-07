# 无头案 S03E20–E21 字幕

使用独立数据根，不往济公传 input/output 或审校进度写入。上传端继续使用 upload_ocr_inputs.py 的 --remote-root；新根的 repo 指向共享源码，input/output/ocr 保持独立。

本地私人 .kwjd/subtitle-review-project.json 声明 project 为 wutou-s03、episodes 为 ["S03E20", "S03E21"]，对应 config/ocr/wutou-s03.json。取图、疑难音频、审校决策和完成校验读取这个范围；未声明的旧根仍只接受济公传范围。没有更改生产队列或启动旧字幕监督器。

原片及 transfer.json 到货后核对实际 SHA，先实际查看字幕区域，再运行同版本 VideOCR GPU 有界样片。OCR 配置初始不准入；只有真实样片检查后才准入草稿识别。OCR 输出不是定版。逐句对源画面核对，清晰句一张可读图，检查一次时间轴，对具体异常补图或原音复核，保留空格、不造标点。真实完成且无未解决项才封存 SRT；不复用济公传完成标记。

## 独立母版与后期准备

无头案两回使用 `config/projects/wutou-s03.json`，范围仅 S03E20、S03E21，
不扩大济公传范围。独立数据根的私人 `.kwjd/production-project.json` 必须声明
`schema_version:1`、`project_id:kwjd-wutou-s03` 和
`profile:config/projects/wutou-s03.json`。运行原固定入口时显式传 `--root`；
Worker继承 `KWJD_PROJECT`、`KWJD_DATA_ROOT`，拒绝没有匹配绑定的独立根。

项目选择按明确回目范围而非仅凭S03；串行前置按本项目顺序，E20无需等待E19，
E21仍须E20成片及实际QC发布。无头案使用独立服务名和队列，不能同时占用旧项目
仍活跃的媒体任务。配置存在不表示后期获准：新鲜母版SHA收据、封存源SRT、
实际内容时钟、当前母版样式预览、ASS绑定、原双卡固定链短测与实际磁盘预算仍必需。
源SRT不因母版容器时长差而平移；只从真实时钟证据派生烧录偏移。

固定GFPGAN1.4/A4000、TensorRT RIFE4.6/T10与一次HEVC编码、原混音无损FLAC不变。
无头案采用5%额度暂停线，不继承济公传专用2%例外或其逐个母版的质量豁免。
