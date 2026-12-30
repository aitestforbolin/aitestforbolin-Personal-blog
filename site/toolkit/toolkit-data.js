window.BOLIN_TOOLKIT_DATA = {
  categories: [
    { id: "all", label: "全部工具" },
    { id: "av", label: "音视频处理" },
    { id: "image", label: "图片获取与处理" },
    { id: "doc", label: "文档与 PDF" },
    { id: "web", label: "网页归档与抓取" },
    { id: "transfer", label: "跨设备互传" }
  ],
  riskMeta: {
    local: {
      label: "纯本地 · 0 账号风险",
      short: "纯本地",
      tone: "local",
      hint: "完全在自己电脑离线运行，不联网、不碰任何账号，隐私文件不出门。"
    },
    public: {
      label: "公开免登 · 无需账号",
      short: "公开免登",
      tone: "public",
      hint: "抓取公开网页/订阅源，不需要登录个人账号，不涉及主力账号安全。"
    },
    isolated: {
      label: "Chrome 小号配置隔离",
      short: "小号隔离",
      tone: "isolated",
      hint: "公开内容可免登；遇到需要登录/高清画质/防风控时，仅通过 Chrome 独立小号配置（Profile）使用。"
    }
  },
  tools: [
    {
      id: "yt-dlp",
      name: "yt-dlp",
      category: "av",
      risk: "isolated",
      icon: "video-dl",
      accent: "#b9382c",
      tagline: "下载全网视频、纯音频与字幕（支持 YouTube、B站、X、播客等上千站点）",
      replaces: "收费视频下载器、广告满天飞的在线解析网站",
      keywords: "下载 视频 B站 YouTube 字幕 播客 音频 mp3 mp4",
      officialUrl: "https://github.com/yt-dlp/yt-dlp",
      riskNote: "普通公开视频免登即可下载；遇到需登录才给看的高画质或机器人校验，加上 --cookies-from-browser 并明确指向 Chrome 独立小号 Profile。",
      install: [
        { label: "Mac (Homebrew)", cmd: "brew install yt-dlp" },
        { label: "Windows (winget)", cmd: "winget install yt-dlp.yt-dlp" },
        { label: "Python (pip)", cmd: "pip install -U yt-dlp" }
      ],
      manualSteps: [
        "在桌面打开「加工区」文件夹，并在该目录打开终端。",
        "复制视频网页链接，替换下面对应命令里的链接。",
        "如提示需要登录，先在 Chrome 独立小号配置里打开该网站，再用带 Profile cookies 的命令。"
      ],
      commands: [
        { label: "直接下载视频", cmd: 'yt-dlp "这里粘贴视频链接"' },
        { label: "只下载音频并转为 MP3", cmd: 'yt-dlp -x --audio-format mp3 "这里粘贴视频链接"' },
        { label: "借用 Chrome 独立小号配置下载", cmd: 'yt-dlp --cookies-from-browser "chrome:Profile 2" "这里粘贴视频链接"' }
      ]
    },
    {
      id: "ffmpeg",
      name: "FFmpeg",
      category: "av",
      risk: "local",
      icon: "scissors",
      accent: "#2d6b4c",
      tagline: "音视频万能剪刀：压缩体积、无损转格式、抽音频、裁剪片段、合并字幕",
      replaces: "格式工厂、付费在线压缩站、各种带水印的转换软件",
      keywords: "压缩 转格式 mov mp4 抽音频 裁剪 合并 字幕 视频剪辑",
      officialUrl: "https://ffmpeg.org/",
      riskNote: "100% 纯本地运行，断网可用。输出务必写成新文件名，避免覆盖原文件。",
      install: [
        { label: "Mac (Homebrew)", cmd: "brew install ffmpeg" },
        { label: "Windows (winget)", cmd: "winget install Gyan.FFmpeg" }
      ],
      manualSteps: [
        "把要处理的视频或音频复制一份放进桌面「加工区」文件夹。",
        "在「加工区」打开终端，选择下面对应的一条常用命令。",
        "把命令里的 input 和 output 改成实际文件名后回车。"
      ],
      commands: [
        { label: "转成通用 MP4 并适度压缩", cmd: "ffmpeg -i input.mov -vcodec libx264 -crf 24 output.mp4" },
        { label: "从视频里快速抽出音频", cmd: "ffmpeg -i input.mp4 -vn -acodec libmp3lame audio.mp3" },
        { label: "无损截取片段（1分到2分30秒）", cmd: "ffmpeg -ss 00:01:00 -to 00:02:30 -i input.mp4 -c copy clip.mp4" }
      ]
    },
    {
      id: "whisper",
      name: "Whisper",
      category: "av",
      risk: "local",
      icon: "mic",
      accent: "#3b5998",
      tagline: "本地离线语音转文字，把视频、播客、会议录音转成逐字稿或字幕",
      replaces: "按小时收费的语音转写会员、担心泄密的云端录音转文字工具",
      keywords: "语音转文字 逐字稿 字幕 会议录音 播客 听写 MacWhisper faster-whisper",
      officialUrl: "https://github.com/openai/whisper",
      riskNote: "模型下载到本地后完全离线识别，私密会议录音与语音备忘录不上传任何服务器。",
      install: [
        { label: "Python (官方 Whisper)", cmd: "pip install -U openai-whisper" },
        { label: "Mac 图形界面版", cmd: "官网安装 MacWhisper（拖入音频即转写）" }
      ],
      manualSteps: [
        "先确认电脑已装好 FFmpeg，再将录音/视频副本放入「加工区」。",
        "Mac 图形版（MacWhisper）直接拖入文件选语言即可。",
        "命令行版在「加工区」打开终端运行下方命令，同目录会自动生成 .txt 和 .srt 文件。"
      ],
      commands: [
        { label: "中文语音转文字（均衡精度）", cmd: "whisper 录音.mp3 --language Chinese --model medium" },
        { label: "快速粗转（速度优先）", cmd: "whisper 录音.mp3 --language Chinese --model small" }
      ]
    },
    {
      id: "gallery-dl",
      name: "gallery-dl",
      category: "image",
      risk: "isolated",
      icon: "gallery",
      accent: "#9a4d2e",
      tagline: "图片界的 yt-dlp：批量保存高清原图、图集、漫画与社媒配图",
      replaces: "一张张右键另存为、收费批量抓图插件",
      keywords: "批量下载 图片 原图 图集 漫画 Instagram X Pixiv Reddit",
      officialUrl: "https://github.com/mikf/gallery-dl",
      riskNote: "公开图集可免登；需登录的站点只从 Chrome 独立小号配置读取 Cookie，避免高频刷全站。",
      install: [
        { label: "Mac (Homebrew)", cmd: "brew install gallery-dl" },
        { label: "Python (pip)", cmd: "pip install -U gallery-dl" }
      ],
      manualSteps: [
        "在「加工区」新建一个空文件夹并在此打开终端。",
        "复制目标图集或单条帖子链接，替换下方命令中的链接。",
        "回车后会自动按站点和作者分类建好文件夹保存原图。"
      ],
      commands: [
        { label: "下载公开图集原图", cmd: 'gallery-dl "这里粘贴图集链接"' },
        { label: "借助 Chrome 独立小号配置下载", cmd: 'gallery-dl --cookies-from-browser "chrome:Profile 2" "这里粘贴链接"' }
      ]
    },
    {
      id: "imagemagick",
      name: "ImageMagick",
      category: "image",
      risk: "local",
      icon: "sliders",
      accent: "#6d4c8a",
      tagline: "图片批量工厂：一键批量改尺寸、压体积、HEIC/WebP 转 JPG、加水印",
      replaces: "限制张数的在线压缩网站、付费批量修图工具",
      keywords: "图片压缩 改尺寸 批量 转换 HEIC WebP JPG PNG 水印",
      officialUrl: "https://imagemagick.org/",
      riskNote: "纯本地批处理，照片隐私零外泄。批处理前只对「加工区」里的副本执行。",
      install: [
        { label: "Mac (Homebrew)", cmd: "brew install imagemagick" },
        { label: "Windows (winget)", cmd: "winget install ImageMagick.ImageMagick" }
      ],
      manualSteps: [
        "把需要批量处理的照片复制到桌面「加工区」里。",
        "在「加工区」新建一个名为 output 的空文件夹。",
        "打开终端运行下方命令，新图会整齐输出到 output。"
      ],
      commands: [
        { label: "单张转 JPG 并压缩体积", cmd: "magick input.png -quality 85 output.jpg" },
        { label: "整夹批量缩到宽 1600px 并转 JPG", cmd: 'mkdir -p output && magick mogrify -path output -resize "1600>" -format jpg -quality 85 *.png' }
      ]
    },
    {
      id: "upscayl",
      name: "Upscayl",
      category: "image",
      risk: "local",
      icon: "sparkles",
      accent: "#2a7a78",
      tagline: "自带界面的本地 AI 图片无损放大器，把糊图和老照片一键变高清",
      replaces: "按次收费的在线 AI 高清修复/放大网站",
      keywords: "图片放大 变清晰 高清 修复 老照片 去模糊 AI 图形界面",
      officialUrl: "https://github.com/upscayl/upscayl",
      riskNote: "开源免费且自带图形界面，完全用本机算力放大，个人照片不上传云端。",
      install: [
        { label: "Mac / Windows 图形版", cmd: "从 github.com/upscayl/upscayl Releases 下载安装包" },
        { label: "Mac (Homebrew Cask)", cmd: "brew install --cask upscayl" }
      ],
      manualSteps: [
        "打开 Upscayl 桌面程序（无需敲任何命令）。",
        "选图（或切到 Batch 批量选文件夹），选放大模型（文字/通用选 Real-ESRGAN）。",
        "把输出目录选到「加工区」，点击 Upscayl 等待完成。"
      ],
      commands: [
        { label: "纯图形界面操作", cmd: "打开 Upscayl App → 选图 → 选模型 → 点放大" }
      ]
    },
    {
      id: "birefnet",
      name: "BiRefNet",
      category: "image",
      risk: "local",
      icon: "cutout",
      accent: "#3d6b8a",
      tagline: "高精度本地 AI 抠图引擎：批量生成干净白底 JPG 与透明底 PNG 母版",
      replaces: "按张收费的在线抠图网站、手动一点点抠发丝/衣物边缘",
      keywords: "抠图 去背景 白底图 透明底 PNG JPG 服装 商品图 rembg BiRefNet",
      officialUrl: "https://github.com/ZhengPeng7/BiRefNet",
      riskNote: "纯本地推理运行，个人照片与衣物/商品素材完全不上传任何云端网站。",
      install: [
        { label: "Python (通过 rembg 调用)", cmd: 'pip install "rembg[cpu,cli]"' },
        { label: "官方模型仓库（进阶/GPU）", cmd: "https://github.com/ZhengPeng7/BiRefNet" }
      ],
      manualSteps: [
        "把需要抠图的照片复制到桌面「加工区」里的 input 子文件夹。",
        "首次运行会自动下载 birefnet-general 模型权重到本地缓存。",
        "在「加工区」打开终端运行下方命令，批量生成透明底 PNG。"
      ],
      commands: [
        { label: "单张高精度抠图（透明底 PNG）", cmd: "rembg i -m birefnet-general input.jpg output.png" },
        { label: "整夹批量高精度抠图", cmd: "rembg p -m birefnet-general ./input ./output" }
      ]
    },
    {
      id: "stirling-pdf",
      name: "Stirling-PDF",
      category: "doc",
      risk: "local",
      icon: "pdf",
      accent: "#b53c3c",
      tagline: "本地全能 PDF 面板：合并、拆分、压缩、加/去密码、水印、转 Word 与图片",
      replaces: "各种限次数、收会员且担心泄露合同隐私的在线 PDF 网站",
      keywords: "PDF 合并 拆分 压缩 水印 解密 转Word 合同 隐私",
      officialUrl: "https://github.com/Stirling-Tools/Stirling-PDF",
      riskNote: "运行在本机的本地网页工具，合同、证件、财报全程不出电脑。",
      install: [
        { label: "Docker 一键本地运行", cmd: "docker run -d -p 8080:8080 --name stirling-pdf docker.stirlingpdf.com/stirlingtools/stirling-pdf:latest" },
        { label: "桌面安装包（免 Docker）", cmd: "在 github.com/Stirling-Tools/Stirling-PDF Releases 下载桌面版" }
      ],
      manualSteps: [
        "启动本地 Stirling-PDF 桌面版（或启动 Docker 容器）。",
        "在浏览器打开 http://localhost:8080 即可使用完整中文功能面板。",
        "拖入「加工区」的 PDF 文件处理完直接下载回本地。"
      ],
      commands: [
        { label: "本地浏览器访问地址", cmd: "http://localhost:8080" },
        { label: "轻量替代：命令行合并 PDF（qpdf）", cmd: "qpdf --empty --pages a.pdf b.pdf -- merged.pdf" }
      ]
    },
    {
      id: "markitdown",
      name: "MarkItDown",
      category: "doc",
      risk: "local",
      icon: "markdown",
      accent: "#28588f",
      tagline: "微软开源洗稿神器：把 Word、PPT、Excel、PDF、网页一键转成干净 Markdown 喂给 AI",
      replaces: "手动一页页复制 PPT/PDF 粘贴给 AI、格式乱成一团",
      keywords: "Markdown PPT Word Excel PDF 转文本 喂给AI 清洗 文档",
      officialUrl: "https://github.com/microsoft/markitdown",
      riskNote: "微软官方开源，纯本地解析文档，不依赖云端上传。",
      install: [
        { label: "Python (pip 完整版)", cmd: 'pip install "markitdown[all]"' }
      ],
      manualSteps: [
        "把需要喂给 AI 的 PPT、Word、Excel 或 PDF 复制进「加工区」。",
        "在「加工区」打开终端运行下方命令。",
        "生成的 .md 文件可直接发给 AI 分析。"
      ],
      commands: [
        { label: "单文件转 Markdown", cmd: "markitdown 文件名.pptx -o 输出.md" },
        { label: "直接输出到终端查看", cmd: "markitdown 文件名.docx" }
      ]
    },
    {
      id: "pandoc",
      name: "Pandoc",
      category: "doc",
      risk: "local",
      icon: "book",
      accent: "#7a5b2e",
      tagline: "文档界的万能翻译官：Word、Markdown、HTML、EPUB 电子书之间自由互转",
      replaces: "收费电子书转换器、格式错乱的在线文档转换站",
      keywords: "文档转换 Word Markdown EPUB 电子书 HTML 格式互转",
      officialUrl: "https://pandoc.org/",
      riskNote: "开源界元老级本地工具，完全离线，极其稳定。",
      install: [
        { label: "Mac (Homebrew)", cmd: "brew install pandoc" },
        { label: "Windows (winget)", cmd: "winget install JohnMacFarlane.Pandoc" }
      ],
      manualSteps: [
        "将原文档副本放入「加工区」文件夹并打开终端。",
        "运行下面对应方向的互转命令（输入文件在前，-o 后面写目标文件名）。",
        "回车即在同目录生成目标格式文件。"
      ],
      commands: [
        { label: "Markdown 转 Word (.docx)", cmd: "pandoc 笔记.md -o 成品.docx" },
        { label: "Word 转 Markdown", cmd: "pandoc 报告.docx -o 报告.md" },
        { label: "Markdown 转 EPUB 电子书", cmd: "pandoc 长文.md -o 电子书.epub" }
      ]
    },
    {
      id: "mineru-marker",
      name: "MinerU / Marker",
      category: "doc",
      risk: "local",
      icon: "scan",
      accent: "#516134",
      tagline: "专啃难搞 PDF：双栏论文、复杂表格、扫描版研报精准转可编辑文字",
      replaces: "昂贵的 OCR 会员软件、复制出来全是乱码的 PDF 阅读器",
      keywords: "PDF 扫描件 OCR 论文 研报 表格 双栏 精准识别",
      officialUrl: "https://github.com/opendatalab/MinerU",
      riskNote: "开源本地识别引擎，复杂研报、内部文档无需上传到外部 OCR 网站。",
      install: [
        { label: "Marker (pip 安装)", cmd: "pip install marker-pdf" },
        { label: "MinerU (pip 安装)", cmd: "pip install -U magic-pdf" }
      ],
      manualSteps: [
        "普通文字版 PDF 优先用 MarkItDown；双栏、表格错位或扫描件再用它。",
        "把 PDF 复制进「加工区」，在终端运行下方 Marker 命令（首次自动下载模型）。",
        "完成后打开输出目录即可拿到保留表格与图片的 Markdown。"
      ],
      commands: [
        { label: "Marker 转换单份复杂 PDF", cmd: "marker_single 研报.pdf --output_dir ./output" }
      ]
    },
    {
      id: "singlefile",
      name: "SingleFile",
      category: "web",
      risk: "isolated",
      icon: "archive",
      accent: "#2d6073",
      tagline: "一键把任意网页（含图片、排版）存成单个离线 HTML 文件，永久防删帖防 404",
      replaces: "截图截十张拼长图、收藏夹里过半年全变 404 失效链接",
      keywords: "网页保存 离线归档 防删帖 404 HTML 收藏 浏览器插件",
      officialUrl: "https://github.com/gildas-lormeau/SingleFile",
      riskNote: "开源浏览器扩展，无后端上报。需登录的文章建议在 Chrome 独立小号配置里保存。",
      install: [
        { label: "浏览器官方商店安装", cmd: "在 Chrome / Edge / Firefox 官方扩展商店搜索 “SingleFile” 安装" }
      ],
      manualSteps: [
        "把 SingleFile 扩展装到浏览器工具栏。",
        "看到想永久留存的文章，等图片加载完点一下 SingleFile 图标。",
        "自动下载单个 .html 文件，断网双击也能原样打开。"
      ],
      commands: [
        { label: "图形扩展操作", cmd: "打开目标网页 → 点击浏览器右上角 SingleFile 图标 → 保存单个 HTML" }
      ]
    },
    {
      id: "rsshub",
      name: "RSSHub + RSS",
      category: "web",
      risk: "public",
      icon: "rss",
      accent: "#c46d24",
      tagline: "把博客、UP主、社媒与公告转成无算法的干净信息流，集中订阅不再刷屏",
      replaces: "被推荐算法牵着走、每天挨个打开十几个 App 检查有没有更新",
      keywords: "订阅 信息流 RSS 博客 UP主 追踪 更新 防算法 Follow NetNewsWire",
      officialUrl: "https://docs.rsshub.app/",
      riskNote: "绝大多数公共博客与公开站点免登即可订阅，无需交出主力账号。",
      install: [
        { label: "Mac 免费开源阅读器", cmd: "brew install --cask netnewswire" },
        { label: "跨平台参考", cmd: "可选 NetNewsWire（苹果生态免费开源）或 Folo / FreshRSS" }
      ],
      manualSteps: [
        "安装顺手的 RSS 阅读器（Mac/iPhone 推荐纯免费开源的 NetNewsWire）。",
        "在阅读器里点「添加订阅」，粘贴网站网址或 RSSHub 路由链接。",
        "每天只看这一个干净清单，远离算法推送。"
      ],
      commands: [
        { label: "RSSHub 官方路由文档", cmd: "https://docs.rsshub.app/routes/new-media" }
      ]
    },
    {
      id: "playwright",
      name: "Playwright",
      category: "web",
      risk: "isolated",
      icon: "bot",
      accent: "#3f6246",
      tagline: "微软开源自动化浏览器：自动翻页、批量抓榜单、导出网页表格或整页 PDF",
      replaces: "人工一页页复制粘贴几百条网页数据、收费可视化爬虫软件",
      keywords: "自动化 浏览器 爬虫 抓取 翻页 导出 收藏夹 榜单 表格",
      officialUrl: "https://playwright.dev/",
      riskNote: "强隔离工具！凡涉及登录态页面，只允许运行在 Chrome 独立小号配置或独立隔离目录中。",
      install: [
        { label: "Node.js 环境", cmd: "npm init -y && npm i -D playwright && npx playwright install chromium" },
        { label: "Python 环境", cmd: "pip install playwright && playwright install chromium" }
      ],
      manualSteps: [
        "适合临时数据抓取或固定脚本复跑，把脚本放进「加工区」独立子目录。",
        "执行对应脚本即可自动导出 .csv / .pdf / 截图。"
      ],
      commands: [
        { label: "快速把网页打印成整页 PDF", cmd: 'npx playwright pdf "https://example.com" page.pdf' },
        { label: "快速截取网页长图", cmd: 'npx playwright screenshot --full-page "https://example.com" full.png' }
      ]
    },
    {
      id: "localsend",
      name: "LocalSend",
      category: "transfer",
      risk: "local",
      icon: "share",
      accent: "#217066",
      tagline: "开源全平台“隔空投送”：手机、电脑、平板同 Wi-Fi 原画质极速互传文件",
      replaces: "微信文件传输助手压缩画质、网盘限速、反复插数据线",
      keywords: "传文件 互传 手机传电脑 隔空投送 AirDrop 局域网 原图 不限速",
      officialUrl: "https://localsend.org/",
      riskNote: "纯局域网点对点加密传输，文件不经过外部服务器，无账号、无广告。",
      install: [
        { label: "Mac (Homebrew)", cmd: "brew install --cask localsend" },
        { label: "Windows (winget)", cmd: "winget install LocalSend.LocalSend" },
        { label: "手机端", cmd: "在 App Store / Google Play 搜索 LocalSend 官方免费版" }
      ],
      manualSteps: [
        "确保手机和电脑连在同一个 Wi-Fi 下，两边同时打开 LocalSend。",
        "发送方切到「发送」，选中照片、视频或整个文件夹。",
        "点击列表中的另一台设备，接收方点确认即秒传完成。"
      ],
      commands: [
        { label: "纯图形界面", cmd: "两台设备连同 Wi-Fi → 同时打开 LocalSend → 选文件点接收设备" }
      ]
    }
  ]
};
