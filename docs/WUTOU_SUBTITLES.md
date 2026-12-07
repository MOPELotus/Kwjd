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

实际样式预览沿用 `scripts/jigong_style_preview.py`，无头案必须显式传
`--episode S03E20`（或S03E21）、独立 `--root`、对应封存 `--srt`、独立
`--area <root>/post/styles/preview-...` 和具体 `--times`。新分支要求真实完整
native25母版收据及封存源字幕，按收据真实时长限制取样；输出只是临时预览，
不会自动批准样式或生成生产许可。实际FFmpeg日志须确认Tesla T10及绑定MiSans，
人工查看图片后才能记录新母版样式证据。复用字体与模板字节不等于复用旧批准。

上传期间可运行纯工具 `scripts/received_master_tick.py --root ... --thread <原根UUID>
--notify` 观察新到货收据。只在新SHA母版真实完整到货时，通过官方queue接续原根一次，
不以审图批次结束作触发、不启动模型监督器或额外Worker。真实额度未知或低于5%时保存
待办，后台上传继续；两份到货均通知后写完成标记供本地timer条件退出。该事件通知不代表
时钟/样式/后期生产已通过。私人线程、根路径与systemd单元不进入仓库。

现有固定环境可通过独立根的 `post/face-venv` 私人符号链接复用：仍逐包检查锁定
版本，若共享环境版本不同则报错，不允许安装器借链接修改共享环境。模型可复制到
独立tools并核验原SHA；原TRT引擎/模型的实际身份继续由原provenance和哈希验证。
后端配置、启动器、短测、样式、时钟、准入和缓存保持新根独立，不复用旧质量批准。
样式预览使用CPU解码与物理T10 NVENC编码，保留实际编码器枚举/选择日志；CUDA解码
上下文会隐藏设备名时不能据此宣称完成硬件设备验证。

实际到货发现E20首次stream-copy截尾保留末P参考包却漏其后两B显示时刻。
不能只凭25fps名义元数据与首中尾抽样交接：接收器在发布canonical/收据前增加完整
整数PTS零起点连续CFR核验，发现gap保留partial并拒绝发布。修复须保留原件/旧SHA，
用实际重排组边界无损收尾后核对连续PTS、解码和保留压缩包/PCM身份，再冻结新SHA；
不补帧、挪帧、重编码或冒用旧样式/时钟批准。

`scripts/verify_lossless_master_prefix.py` 是只读派生核验器：独立核验候选完整CFR，
逐个比较保留视频包的压缩SHA/PTS/DTS/duration/flags，并将候选全部24bit混音PCM
与原母版等长样本前缀逐字节散列比较。它不发布媒体、不批准质量、不伪造网络上传收据。

整回在唯一既有媒体Worker后台运行后，`scripts/wutou_progress_tick.py` 可按小时
读取独立根的作业、真实分段身份、阶段结果、发布状态和收据。普通WAIT_GPU/WAIT_DISK
由原Worker重试，不因此反复唤醒模型；只有新成片待实际QC、实际失败、新真实收据或
已发布上一回后的下回提交等新动作，才在真实额度≥5%时通知原根一次。该工具不作
质量批准、字幕封存、收据创建、媒体提交或清理，不干预济公传定时器。
