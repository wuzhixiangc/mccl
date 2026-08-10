# mcclient 官方启动器实例项目

## 目标

新增 `runs/mcclient-versions`，以版本清单驱动的方式构建可供 Minecraft
官方启动器使用的独立 gameDir。首个版本为 Minecraft 1.21.11。

这个项目交付的是完整实例体验，但运行机制仍是 Fabric Loader 加载
Fabric API 和 mcclientmod。它不会修改、注入或重新打包 Mojang 客户端
jar，也不会将 Minecraft libraries、assets、natives 或版本文件提交到仓库。

## 目录格式

可提交的版本定义：

```text
runs/mcclient-versions/
  versions/1.21.11/
    instance.toml
    game-template/
      INSTANCE_README.txt
      config/mcclient/functions/README.txt
      config/mcclient/structures/README.txt
```

本地生成内容：

```text
runs/mcclient-versions/
  .cache/
  instances/1.21.11/game/
    .mcclient-instance.json
    mods/
      mcclient-1.0.0.jar
      fabric-api-0.141.2+1.21.11.jar
    config/mcclient/
```

`.cache` 和 `instances` 已加入项目级 `.gitignore`。

清单固定 Minecraft、Java、Fabric Loader、Fabric API、Fabric Installer、
mcclientmod Gradle task、输出匹配规则、下载 URL 和 SHA-256。增加新版本时
只新增清单和模板；公用的下载、构建、staging 和诊断代码不复制。

## 准备与所有权规则

`prepare` 默认运行 mcclientmod `remapJar`，校验并缓存 Fabric API，然后
生成 gameDir。`--install-loader` 可额外运行 Fabric Installer；安装器使用
`-noprofile`，因此工具不改写 `launcher_profiles.json`。

实例根目录的 `.mcclient-instance.json` 记录工具管理的两个 jar 及其哈希。
重复执行时只删除上一份元数据列出的受管 jar，再原子替换新 jar。模板采用
“只复制缺失文件”策略。因此用户添加的 mod、存档、配置、截图和资源包会被
保留，用户已经修改的模板文件也不会被覆盖。

下载先写入同目录临时文件，哈希匹配后再原子替换。`--offline` 只接受已存在
且哈希正确的缓存，避免离线时误用损坏文件。

## 官方启动器流程

1. 执行 `prepare 1.21.11`。
2. 在官方启动器中创建或选择 Fabric Loader 0.18.4 / Minecraft 1.21.11
   安装项。
3. 将该安装项的“游戏目录”设置为 `path 1.21.11` 输出的绝对路径。
4. 从该安装项启动游戏。

官方启动器仍负责下载和许可管理 Minecraft 本体资源。实例工具不处理账号、
token，也不启动 GUI。

## `versions` 自定义版本模式

后续增加 `install-version 1.21.11`，可直接在官方 Minecraft home 中生成：

```text
versions/mcclient-1.21.11/
  mcclient-1.21.11.json
  mcclient-mods.txt
  .mcclient-version.json
  mods/
    mcclient-1.0.0.jar
    fabric-api-0.141.2+1.21.11.jar
```

命令先使用固定版本 Fabric Installer 准备 loader profile 和 libraries，再从
安装器生成的 Fabric JSON 派生 `mcclient-1.21.11.json`。派生版本仍然
`inheritsFrom` 官方 `1.21.11`，保留 Fabric main class 和 libraries，并追加
`-Dfabric.addMods=@.../mcclient-mods.txt`。mod 列表中的绝对路径指向该版本
目录内的 mcclient 和 Fabric API；使用列表文件可正确处理 Minecraft home
路径中的空格，也避免 Windows 和 Unix 路径分隔符差异。

这种方式不需要在启动器中设置自定义游戏目录。重启启动器后创建安装项并选择
`mcclient-1.21.11` 即可，存档、配置、服务器列表等继续使用默认 Minecraft
home。相应地，默认 `mods/` 中的其他 Fabric 模组也会一起被扫描；需要严格
隔离时仍应使用原有 gameDir 模式。

版本安装的元数据只声明工具管理的两个 mod jar。重复安装原子替换版本 JSON、
mod 列表、元数据和旧受管 jar，保留版本目录中的未知文件。它不生成或修改
Mojang jar，也不改写 `launcher_profiles.json`。

## 验证

2026-08-06 本地执行：

- `PYTHONPATH=src python -m pytest tests -q`
  - 11 passed
  - 覆盖清单解析和校验、版本选择和路径安全、下载哈希和离线缓存、
    Gradle 调用、remapped jar 选择、模板合并、保留用户文件、旧受管 jar
    更新、元数据、Fabric Installer 参数、doctor 和 CLI。
  - 新增覆盖 launcher version ID 校验、Fabric JSON 派生、带空格路径的
    `fabric.addMods` 列表、幂等更新、未知文件保留、离线前置条件和损坏诊断。
- `./gradlew remapJar --no-daemon --max-workers=1`
  - BUILD SUCCESSFUL。
- `python -m mcclient_versions prepare 1.21.11 --skip-build`
  - 成功生成 `instances/1.21.11/game`。
  - 成功下载并验证 Fabric API
    `6c1d0c4fdd2d82b56073188e4cad2882c80e0ed9227ca373469a420d1cf6a974`。
- `python -m mcclient_versions doctor 1.21.11`
  - Java 21 正常。
  - 本机已有匹配的 Fabric Loader 0.18.4 profile。
  - 实例元数据和两个受管 mod 校验正常。
- 使用带空格路径的临时 Minecraft home 执行真实
  `install-version 1.21.11 --skip-build`：
  - Fabric Installer 1.1.2 成功安装 Loader 0.18.4 及其 libraries。
  - 成功生成 `versions/mcclient-1.21.11` 和两个受管 mod。
  - `doctor-version 1.21.11` 验证 Java 21、基础 1.21.11、Fabric profile/
    libraries、自定义 JSON、mod 列表和哈希全部正常。
  - 临时目录在验证后删除，未修改用户现有官方启动器目录，也未启动 GUI。

集成验证未运行 Minecraft GUI，也未执行 `--install-loader`；Fabric Installer
命令和固定版本参数由单元测试替身验证，避免测试过程修改用户启动器目录。

## 限制

- 一个新 Minecraft 版本不能仅通过改版本号获得兼容性。mcclientmod 使用
  Mojang mappings、Fabric API、mixins 和版本相关协议，新增清单前必须先让
  mod 源码在目标版本成功构建并测试。
- doctor 通过官方 Minecraft home 下的 Fabric 版本目录名识别 loader
  profile；非标准第三方布局不会被识别。
- 官方启动器的版本资源仍在其全局 Minecraft home 中；gameDir 隔离的是
  实例数据，而不是重新分发一份完整的 Minecraft 安装。
- `versions` 模式依赖官方基础 1.21.11、Fabric libraries 和默认 Minecraft
  home；它是可选择的 launcher version，不是包含 Mojang 本体资源的独立包。
- 因 `fabric.addMods` 使用安装位置的绝对列表文件路径，移动已安装的自定义
  版本目录后应重新运行 `install-version` 以刷新路径。
