window.BOLIN_TOOLKIT_DATA = {
  updatedAt: "2026-12-21",
  safetyRules: [
    {
      id: "workspace",
      icon: "folder",
      title: "只动「加工区」副本",
      desc: "在桌面建专用「加工区」文件夹，处理前先复制文件进去，绝不直接改原件。"
    },
    {
      id: "official",
      icon: "shield",
      title: "只装公认大牌原版",
      desc: "Mac 用 Homebrew、Windows 用 winget 或 GitHub 官方原版，拒用搜索引擎“绿色下载器”。"
    },
    {
      id: "burner",
      icon: "browser",
      title: "登录类走 Chrome 小号配置",
      desc: "在 Chrome 新建独立账号配置（Profile）专门登录 AI 小号，需要 Cookie 时统一只从该配置读取，绝不碰主力账号。"
    }
  ],
  categories: [
    { id: "all", label: "全部工具", short: "全部" },
    { id: "av", label: "音视频处理", short: "音视频" },
    { id: "image", label: "图片获取与处理", short: "图片" },
    { id: "doc", label: "文档与 PDF", short: "文档 / PDF" },
    { id: "web", label: "网页归档与抓取", short: "网页 / 抓取" },
    { id: "transfer", label: "跨设备互传", short: "传文件" }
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
      riskNote: "普通公开视频免登即可下载；遇到需登录才给看的高画质或机器人校验，加上 --cookies-from-browser 并明确指向你的 Chrome 独立小号 Profile（如 chrome:Profile 2）。",
      aiPrompt: "请帮我用 yt-dlp 下载这个链接的【视频 / 纯音频 / 中英文字幕】：___。请把输出保存到桌面「加工区」文件夹里；如果需要登录态，请只从我专门的 Chrome 独立小号配置（Profile）读取 cookies，绝不要碰我的 Chrome 日常主力账号。",
      install: [
        { label: "Mac (Homebrew)", cmd: "brew install yt-dlp" },
        { label: "Windows (winget)", cmd: "winget install yt-dlp.yt-dlp" },
        { label: "Python (pip)", cmd: "pip install -U yt-dlp" }
      ],
      manualSteps: [
        "在桌面打开「加工区」文件夹，并在该目录打开终端。",
        "复制视频网页链接，粘贴到下面对应的现成命令里替换链接。",
        "如果提示需要登录或画质受限，先在 Chrome 独立小号配置（Profile）里打开一次该网站，再用带指定 Profile cookies 的命令。"
      ],
      commands: [
        { label: "直接下载视频（最常用）", cmd: 'yt-dlp "这里粘贴视频链接"' },
        { label: "只下载音频并转为 MP3", cmd: 'yt-dlp -x --audio-format mp3 "这里粘贴视频链接"' },
        { label: "借用 Chrome 独立小号配置下载（按实际 Profile 名替换）", cmd: 'yt-dlp --cookies-from-browser "chrome:Profile 2" "这里粘贴视频链接"' }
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
      riskNote: "100% 纯本地运行，断网可用。唯一要注意的是输出务必写成新文件名，避免覆盖原文件。",
      aiPrompt: "请给我一条 FFmpeg 命令，处理桌面「加工区」文件夹里的 ___ 文件，目标是：【压缩到 50MB 以内 / 转成 mp4 / 提取纯音频 mp3 / 截取 00:01:00 到 00:02:30】。请输出为新文件名，不要覆盖原文件。",
      install: [
        { label: "Mac (Homebrew)", cmd: "brew install ffmpeg" },
        { label: "Windows (winget)", cmd: "winget install Gyan.FFmpeg" }
      ],
      manualSteps: [
        "把要处理的视频或音频【复制】一份放进桌面「加工区」文件夹。",
        "在「加工区」打开终端，选择下面对应的一条常用命令。",
        "把命令里的 input 和 output 改成你的文件名后回车，几秒后即可看到新文件。"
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
      riskNote: "模型下载到本地后完全离线识别，私密会议录音与语音备忘录不会上传到任何第三方服务器。",
      aiPrompt: "请帮我用本地 Whisper（或 faster-whisper）把桌面「加工区」里的音频/视频文件 ___ 转写成中文逐字稿（同时保留一份带时间轴的 srt 字幕或 txt 文本），方便我后续整理。",
      install: [
        { label: "Python (官方 Whisper)", cmd: "pip install -U openai-whisper" },
        { label: "Mac 图形界面版", cmd: "Mac 用户可直接搜索官网安装 MacWhisper（拖入音频即转写）" }
      ],
      manualSteps: [
        "先确认电脑已装好 FFmpeg，再将录音/视频副本放入「加工区」。",
        "Mac 图形版（MacWhisper）直接把文件拖进窗口选语言即可。",
        "命令行版在「加工区」打开终端，运行下方命令，同目录会自动生成 .txt 和 .srt 文件。"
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
      riskNote: "公开图集可免登；遇到需要登录的站点时，务必只从 Chrome 独立小号配置（Profile）读取 Cookie，且不要高频刷全站。",
      aiPrompt: "请帮我用 gallery-dl 批量下载这个页面的高清原图：___，保存到桌面「加工区」的新建子文件夹里。如果需要登录态，请只从我的 Chrome 独立小号配置（Profile）读取 cookies，不要碰主力账号。",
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
        { label: "借助 Chrome 独立小号配置下载（按实际 Profile 名替换）", cmd: 'gallery-dl --cookies-from-browser "chrome:Profile 2" "这里粘贴链接"' }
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
      riskNote: "纯本地批处理，照片隐私零外泄。批处理前切记只对「加工区」里的副本执行。",
      aiPrompt: "请给我一条 ImageMagick（magick）命令，把桌面「加工区」文件夹里所有 ___ 格式的图片，批量【转成 JPG / 宽度缩放到 1600px / 压缩画质到 85%】，并输出到子文件夹 output 中，不要覆盖原图。",
      install: [
        { label: "Mac (Homebrew)", cmd: "brew install imagemagick" },
        { label: "Windows (winget)", cmd: "winget install ImageMagick.ImageMagick" }
      ],
      manualSteps: [
        "把需要批量处理的照片【复制】到桌面「加工区」里。",
        "在「加工区」先新建一个名为 output 的空文件夹。",
        "打开终端运行下方命令，所有处理完的新图都会整齐出现在 output 里。"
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
      icon: "sparkle",
      accent: "#2a7a78",
      tagline: "自带界面的本地 AI 图片无损放大器，把糊图和老照片一键变高清",
      replaces: "按次收费的在线 AI 高清修复/放大网站",
      keywords: "图片放大 变清晰 高清 修复 老照片 去模糊 AI 图形界面",
      officialUrl: "https://github.com/upscayl/upscayl",
      riskNote: "开源免费且自带图形界面，完全用自己电脑本地算力放大，个人照片不上传云端。",
      aiPrompt: "我准备用本地软件 Upscayl 放大桌面「加工区」里的一批模糊图片，请根据图片类型（人像老照片 / 截图文字 / 插画）推荐最合适的内置模型和放大倍数。",
      install: [
        { label: "Mac / Windows 图形版", cmd: "直接从 github.com/upscayl/upscayl 的 Releases 下载安装包" },
        { label: "Mac (Homebrew Cask)", cmd: "brew install --cask upscayl" }
      ],
      manualSteps: [
        "打开 Upscayl 桌面程序（无需敲任何命令）。",
        "第 1 步选图（或切到 Batch 批量选文件夹），第 2 步选放大模型（文字/通用选 Real-ESRGAN）。",
        "第 3 步把输出目录选到「加工区」，点击 Upscayl 等待完成即可。"
      ],
      commands: [
        { label: "纯图形界面操作（无命令行）", cmd: "打开 Upscayl App → 选图 → 选模型 → 点放大" }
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
      aiPrompt: "请帮我用本地 BiRefNet（或 rembg 搭配 birefnet-general 模型）批量处理桌面「加工区」里的图片，分别输出透明底 PNG 和纯白底 JPG 到新建的 output 子文件夹里，不要覆盖原图。",
      install: [
        { label: "Python (通过 rembg 调用 BiRefNet)", cmd: 'pip install "rembg[cpu,cli]"' },
        { label: "官方模型仓库（进阶/GPU）", cmd: "https://github.com/ZhengPeng7/BiRefNet" }
      ],
      manualSteps: [
        "把需要抠图的照片【复制】到桌面「加工区」里的 input 子文件夹。",
        "首次运行会自动下载 birefnet-general 模型权重到本地缓存。",
        "在「加工区」打开终端运行下方命令，即可批量拿到边缘干净的透明底 PNG（如需白底 JPG 可再交给 AI 批量铺白底导出）。"
      ],
      commands: [
        { label: "单张高精度抠图（输出透明底 PNG）", cmd: "rembg i -m birefnet-general input.jpg output.png" },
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
      riskNote: "运行在自己电脑上的本地网页工具，合同、证件、财报全程不出电脑，零泄密风险。",
      aiPrompt: "请帮我检查电脑上有没有安装 Docker 或 Stirling-PDF，并给我一步步在本机启动 Stirling-PDF 本地网页的命令（或者用 qpdf / pypdf 直接处理「加工区」里的 ___ PDF 文件）。",
      install: [
        { label: "Docker 一键本地运行", cmd: "docker run -d -p 8080:8080 --name stirling-pdf docker.stirlingpdf.com/stirlingtools/stirling-pdf:latest" },
        { label: "桌面安装包（免 Docker）", cmd: "可在 github.com/Stirling-Tools/Stirling-PDF Releases 下载官方桌面版" }
      ],
      manualSteps: [
        "启动本地 Stirling-PDF 桌面版（或启动 Docker 容器）。",
        "在浏览器打开 http://localhost:8080，就能看到和在线 PDF 网站一样的中文按钮面板。",
        "直接拖入「加工区」的 PDF 文件点功能按钮，处理完立刻下载回本地。"
      ],
      commands: [
        { label: "启动后浏览器访问地址", cmd: "http://localhost:8080" },
        { label: "轻量替代：命令行合并两个 PDF（qpdf）", cmd: "qpdf --empty --pages a.pdf b.pdf -- merged.pdf" }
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
      aiPrompt: "请用本地 MarkItDown 把桌面「加工区」里的 ___（PPT / Word / Excel / PDF）转换成干净的 Markdown 文件输出到同目录，方便我直接喂给 AI 总结。",
      install: [
        { label: "Python (pip 完整版)", cmd: 'pip install "markitdown[all]"' }
      ],
      manualSteps: [
        "把需要喂给 AI 的 PPT、Word、Excel 或 PDF 复制进「加工区」。",
        "在「加工区」打开终端，运行下方一条命令。",
        "生成的 .md 文件用任意文本编辑器打开全选复制，就能直接发给 AI 深度分析。"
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
      riskNote: "开源界运行了近二十年的元老级本地工具，完全离线，极其稳定。",
      aiPrompt: "请给我一条 Pandoc 命令，把桌面「加工区」里的 ___ 文件转换成 ___ 格式（例如 Markdown 转带目录的 Word，或 Word 转 EPUB 电子书），并保存到同目录的新文件里。",
      install: [
        { label: "Mac (Homebrew)", cmd: "brew install pandoc" },
        { label: "Windows (winget)", cmd: "winget install JohnMacFarlane.Pandoc" }
      ],
      manualSteps: [
        "将原文档副本放入「加工区」文件夹并打开终端。",
        "运行下面对应方向的互转命令（输入文件在前，-o 后面写想要的新文件名）。",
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
      aiPrompt: "我桌面「加工区」里有一份带表格/双栏/扫描页的复杂 PDF：___，请帮我用本地 Marker 或 MinerU 把它高保真提取成 Markdown（保留表格结构），输出到新建子文件夹里。",
      install: [
        { label: "Marker (pip 安装)", cmd: "pip install marker-pdf" },
        { label: "MinerU (pip 安装)", cmd: "pip install -U magic-pdf" }
      ],
      manualSteps: [
        "普通文字版 PDF 优先用 MarkItDown；只有遇到双栏、表格错位或扫描件才请出它。",
        "把 PDF 复制进「加工区」，在终端运行下方 Marker 命令（首次会自动下载模型）。",
        "完成后打开输出目录，即可拿到保留表格与图片的整洁 Markdown。"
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
      riskNote: "开源浏览器扩展，无后端上报。需要登录才能看的文章，装在你的 Chrome 独立小号配置（Profile）里点一下即存。",
      aiPrompt: "我已经用 SingleFile 把网页存成离线 HTML 放在桌面「加工区」里了，文件名是 ___，请帮我提取里面的正文核心观点并整理成 Markdown 笔记。",
      install: [
        { label: "浏览器官方商店安装", cmd: "在 Chrome / Edge / Firefox 官方扩展商店搜索 “SingleFile” 安装" }
      ],
      manualSteps: [
        "把 SingleFile 插件装到浏览器右上角工具栏（建议 Chrome 独立小号配置也装一个）。",
        "看到想永久留存的好文章，等页面图片加载完，点一下 SingleFile 图标。",
        "浏览器会自动下载一个独立的 .html 文件，断网双击也能原样打开阅读。"
      ],
      commands: [
        { label: "图形扩展操作（点图标即存）", cmd: "打开目标网页 → 点击浏览器右上角 SingleFile 图标 → 保存单个 HTML" }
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
      riskNote: "绝大多数公共博客与公开站点免登即可订阅；无需交出主力账号。",
      aiPrompt: "我想追踪这几个网站/创作者的更新：___。请帮我查出它们对应的 RSS 地址或 RSSHub 路由规则，整理成可直接导入阅读器的订阅链接清单。",
      install: [
        { label: "Mac 免费开源阅读器", cmd: "brew install --cask netnewswire" },
        { label: "跨平台阅读器参考", cmd: "可选 NetNewsWire（苹果生态免费开源）或 Folo / FreshRSS" }
      ],
      manualSteps: [
        "安装一个顺手的 RSS 阅读器（Mac/iPhone 推荐纯免费开源的 NetNewsWire）。",
        "在阅读器里点「添加订阅」，粘贴网站网址或 RSSHub 路由链接。",
        "以后每天只看这一个干净清单，彻底告别信息焦虑与算法推送。"
      ],
      commands: [
        { label: "RSSHub 官方路由文档检索", cmd: "https://docs.rsshub.app/routes/new-media" }
      ]
    },
    {
      id: "playwright",
      name: "Playwright",
      category: "web",
      risk: "isolated",
      icon: "bot",
      accent: "#3f6246",
      tagline: "微软开源自动化浏览器：让 AI 替你自动翻页、批量抄榜单、导出收藏夹数据",
      replaces: "人工一页页复制粘贴几百条网页数据、收费可视化爬虫软件",
      keywords: "自动化 浏览器 爬虫 抓取 翻页 导出 收藏夹 榜单 表格",
      officialUrl: "https://playwright.dev/",
      riskNote: "强隔离工具！凡涉及登录态页面，只允许运行在 Chrome 独立小号配置（Profile）或独立隔离目录中，控制抓取频率。",
      aiPrompt: "请帮我写一段轻量 Playwright 脚本，在桌面「加工区」运行：访问 ___ 页面，把里面的【标题 / 链接 / 日期】整理成 CSV 表格保存下来。如涉及登录态，请严格使用 Chrome 独立小号配置文件（绝不碰日常主力账号），并加上温和的翻页间隔。",
      install: [
        { label: "Node.js 环境", cmd: "npm init -y && npm i -D playwright && npx playwright install chromium" },
        { label: "Python 环境", cmd: "pip install playwright && playwright install chromium" }
      ],
      manualSteps: [
        "这个工具天生最适合“你提需求、AI 写一次性小脚本”来用，平时完全不用手写。",
        "如果以后要复跑某个固定抓取脚本，把它和说明一起存进「加工区」固定子目录。",
        "跑脚本时只在终端执行 python script.py，结果会自动吐成 Excel 可打开的 .csv 文件。"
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
      riskNote: "纯局域网点对点加密传输，文件不经过任何外部服务器，无账号、无广告。",
      aiPrompt: "我在手机和电脑之间用 LocalSend 互传文件时搜不到对方设备，请给我一份 30 秒排查清单（同一 Wi-Fi / AP 隔离 / 防火墙端口 53317）。",
      install: [
        { label: "Mac (Homebrew)", cmd: "brew install --cask localsend" },
        { label: "Windows (winget)", cmd: "winget install LocalSend.LocalSend" },
        { label: "手机端", cmd: "直接在 App Store / Google Play 搜索 LocalSend 官方免费版" }
      ],
      manualSteps: [
        "确保手机和电脑连在同一个 Wi-Fi 下，两边同时打开 LocalSend。",
        "发送方切到「发送」，选中照片、视频或整个文件夹。",
        "点一下列表中出现的另一台设备名字，接收方点确认即秒传完成。"
      ],
      commands: [
        { label: "纯图形界面（无需敲命令）", cmd: "两台设备连同 Wi-Fi → 同时打开 LocalSend → 选文件点接收设备" }
      ]
    }
  ],
  skillKit: {
    guardrails: [
      {
        id: "scenario",
        icon: "sparkles",
        title: "按卡点找武器，不背 Skill 名",
        desc: "遇到决策纠结、代码黑盒、周末复盘或自动发布 403 时，直接扫一眼这面墙就能想起该叫谁。"
      },
      {
        id: "invoke",
        icon: "bot",
        title: "一键复制呼出口令",
        desc: "主动 Skill 不会自己弹出；点「复制呼出口令」贴给 AI，立刻按既定规则启动执行。"
      },
      {
        id: "split",
        icon: "shield",
        title: "主动与后台分离",
        desc: "定时自动运行的 6 个栏目发布与静默捕获 Skill 收在底部折叠区，不挤占日常视线。"
      }
    ],
    categories: [
      { id: "all", label: "全部主动 Skill", short: "全部" },
      { id: "decision", label: "决策与分析", short: "决策" },
      { id: "engineering", label: "代码与工程", short: "工程" },
      { id: "review", label: "复盘与知识库", short: "复盘" }
    ],
    manualSkills: [
      {
        id: "model-fusion",
        name: "model-fusion",
        title: "多模型并行审议（Fusion）",
        category: "decision",
        platform: "Antigravity · OpenRouter",
        icon: "fusion",
        accent: "#8f3d2e",
        whenToUse: "面对重要决策、复杂分析、方案选型，或单一模型回答拿不准方向时",
        tagline: "并行拉 3 家大模型（Anthropic + OpenAI + DeepSeek）独立作答，自动打印实际美元成本并输出批判性做减法裁判报告。",
        keywords: "多模型 决策 分析 审议 裁判 对比 fusion OpenRouter Claude OpenAI DeepSeek 做减法",
        invokePrompt: "请使用 model-fusion（standard 档）帮我审议以下问题，独立对比多模型视角并给出批判性做减法的裁判结论：\n\n___",
        where: "账号级全局 Skill（Antigravity 任意对话直接呼出；依赖 OpenRouter API）",
        tips: [
          "日常决策/分析默认用 standard 档（实测单次约 $0.0025，性价比极高）。",
          "高风险或影响深远的重大取舍再切 max 档，避免日常滥用高配。",
          "提问前先把你的真实约束、底线与已有选项写清楚，裁判报告会犀利得多。"
        ],
        quickPrompts: [
          {
            label: "标准审议（日常高性价比）",
            cmd: "请用 model-fusion（standard 档）帮我做批判性决策审议：___"
          },
          {
            label: "高配深度审议（重大方向/架构取舍）",
            cmd: "请用 model-fusion（max 档）深度审议以下重大取舍，重点指出我的盲区与该砍掉的选项：___"
          }
        ]
      },
      {
        id: "code-business-lens",
        name: "code-business-lens",
        title: "代码业务透视仪",
        category: "engineering",
        platform: "Antigravity · 通用",
        icon: "lens",
        accent: "#2d6073",
        whenToUse: "拿到脚本、开源项目或自动化代码，想在不写代码的前提下看懂业务逻辑、发现可调旋钮与隐患时",
        tagline: "把代码逆向翻译成非程序员一眼看懂的「业务链路 + 可调旋钮 + 安全修改面板」，也可用于借鉴别人项目思路。",
        keywords: "代码 透视 业务链路 旋钮 脚本 开源项目 非程序员 安全修改 pipeline-map",
        invokePrompt: "请使用 code-business-lens 透视以下文件/项目，帮我拆解业务链路、可调旋钮、潜在隐患，并给出安全修改面板：\n\n___",
        where: "账号级全局 Skill（站内 /pipeline-map/ 顶部也已集成一键带入链路文件按钮）",
        tips: [
          "修改任何自动化脚本前先透视一遍，看清哪些参数安全可调、哪些改动会牵连下游。",
          "看到别人好用的开源项目时，也能直接丢给它拆解核心思路和迁移边界。"
        ],
        quickPrompts: [
          {
            label: "透视单个脚本或项目目录",
            cmd: "请用 code-business-lens 帮我透视 ___，列出业务链路、可调旋钮和隐患。"
          },
          {
            label: "借鉴外部开源项目思路",
            cmd: "请用 code-business-lens 拆解这个开源项目的核心业务思路，告诉我哪些部分值得迁移到我自己的系统：___"
          }
        ]
      },
      {
        id: "weekly-review",
        name: "weekly-review",
        title: "每周复盘与知识库闭环",
        category: "review",
        platform: "Antigravity · 跨平台",
        icon: "review",
        accent: "#3f6246",
        whenToUse: "周末拉取一周 DAILY_BUFFER 写标准化周报、把可复用资产沉淀成认知框架、或给 AI 个人知识库做 Diff 更新时",
        tagline: "四阶段防幻觉复盘闭环：确定性拉取 Gmail 事实底稿 → 模板周报 → 证据锚定沉淀 → AI 个人知识库 Diff 门禁。",
        keywords: "周报 复盘 每周回顾 认知框架 知识库 Diff DAILY_BUFFER 沉淀",
        invokePrompt: "请严格按 weekly-review Skill 执行阶段【1 本周回顾 / 2 证据锚定沉淀 / 3 AI 个人知识库增量更新】，目标周期或素材为：___",
        where: "账号级全局 Skill（内置 scripts/fetch_daily_buffer.py 自动拉全主线程与 _Gemini 线程）",
        tips: [
          "每次只指定一个阶段，不越权跳步，不自动覆盖知识库。",
          "阶段 2 沉淀时坚持以最终产物（仓库/实测记录）为锚，强制输出边界条件与人工抽查建议。",
          "阶段 3 必须先看 Diff 提案并逐条确认，再生成替换文件。"
        ],
        quickPrompts: [
          {
            label: "阶段 1：拉取本周底稿并生成周报",
            cmd: "请按 weekly-review 执行阶段 0+1，拉取 YYYY-MM-DD 至 YYYY-MM-DD 的 DAILY_BUFFER 生成标准周报。"
          },
          {
            label: "阶段 2+3：上传周报后分流沉淀与出 Diff",
            cmd: "请按 weekly-review 对照我上传的周报和现有 AI 个人知识库，分析哪些值得沉淀入认知框架、哪些需要更新知识库 Diff。"
          }
        ]
      },
      {
        id: "github-relay-autopublish",
        name: "github-relay-autopublish",
        title: "免 403 中继自动发布范式",
        category: "engineering",
        platform: "Antigravity · GitHub Actions",
        icon: "relay",
        accent: "#6d4c8a",
        whenToUse: "新建云端定时发布任务、修复自动化直推 main 遇 HTTP 403，或排查 bot 提交不触发 GitHub Pages 部署时",
        tagline: "标准化「中继分支 + Actions 可信校验合入 + 幂等重试 + 显式触发 Pages 部署」工程模板，避免重复踩坑。",
        keywords: "GitHub 403 自动发布 中继分支 Actions Pages 定时任务 无人值守 relay",
        invokePrompt: "请按 github-relay-autopublish 规范，帮我设计/修复这个无人值守自动发布链路（避开直推 main 403，确保合入后稳定触发 Pages 部署）：\n\n___",
        where: "账号级全局 Skill（已验证落地于《新发现》nf-publish 自动发布链路）",
        tips: [
          "云端/定时 Agent 默认权限推 main 容易撞 403，不要硬改权限，直接走中继分支 + Actions 合入。",
          "github-actions[bot] 推送的 commit 不会自动触发下游 workflow，务必显式调用 deploy-pages.yml。"
        ],
        quickPrompts: [
          {
            label: "新建定时发布链路",
            cmd: "我要新建一个定时发布栏目 ___，请按 github-relay-autopublish 规范设计中继分支与 Actions 合入链路。"
          },
          {
            label: "排查 403 或 Pages 不触发",
            cmd: "我的定时发布任务出现 push 403 或合入后未触发 Pages 部署，请按 github-relay-autopublish 规范排查修复：___"
          }
        ]
      }
    ],
    autoSkills: [
      {
        name: "daily-capture",
        trigger: "每轮对话结束前静默检查",
        role: "有新决策、已完成工作或认知变化时，自动追加 DAILY_BUFFER 记录至 Gmail"
      },
      {
        name: "cloud-daily-briefing-publisher",
        trigger: "美股交易日定时任务",
        role: "撰写市场早报观点并由程序自动合并 Yahoo 行情发布"
      },
      {
        name: "new-findings-publisher",
        trigger: "每日 07:00（北京时间）",
        role: "从知识库边缘线索产出《新发现》每日一题长文并经中继分支自动上线"
      },
      {
        name: "polymarket-radar-publisher",
        trigger: "每日 08:00 / 08:15",
        role: "Cloudflare 采集 + GPT 分析防同质化 + Actions 合并发布全球热点雷达"
      },
      {
        name: "roundtable-podcast-publisher",
        trigger: "工作日定时任务",
        role: "纯中文 YouTube 频道 v3.0 双人平等接力播客脚本与音频发布"
      },
      {
        name: "x-intelligence-publisher",
        trigger: "每日定时任务",
        role: "基于 SocialData / TwitterAPI.io 双源素材撰写 X 分类阅读摘要与可参与机会"
      }
    ]
  }
};
