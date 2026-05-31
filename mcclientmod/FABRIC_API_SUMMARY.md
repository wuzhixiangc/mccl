# Minecraft Fabric 1.21.11 客户端插件开发 - API 完整指南

> **版本说明**: 您使用的是 Minecraft 1.21.11 + Fabric Loom 1.15-SNAPSHOT + Fabric Loader 0.18.4 + Fabric API 0.141.2+1.21.11

## 目录
1. [项目配置](#项目配置)
2. [Fabric Loom 基础](#fabric-loom-基础)
3. [客户端开发核心API](#客户端开发核心api)
4. [常用开发任务](#常用开发任务)
5. [重要注意事项](#重要注意事项)

---

## 项目配置

### 当前配置概览
根据您的 `gradle.properties`:
```properties
minecraft_version=1.21.11
loader_version=0.18.4
loom_version=1.15-SNAPSHOT
fabric_api_version=0.141.2+1.21.11
```

### build.gradle 关键配置

#### 1. Mojang Mappings 配置
```gradle
dependencies {
    minecraft "com.mojang:minecraft:${project.minecraft_version}"
    mappings loom.officialMojangMappings()  // 使用官方 Mojang 映射
    modImplementation "net.fabricmc:fabric-loader:${project.loader_version}"
    modImplementation "net.fabricmc.fabric-api:fabric-api:${project.fabric_api_version}"
}
```

**Mojang Mappings 特点**:
- 使用官方命名，更接近 Minecraft 原始代码
- 许可证比 Yarn 更严格，仅供开发使用
- 自 Loom 0.5+ 起支持
- 开发环境中的映射名称在打包时会自动转换为中间名

#### 2. 客户端/服务器代码分离（推荐）
```gradle
loom {
    splitEnvironmentSourceSets()  // 启用环境分离
    
    mods {
        "mcclient" {
            sourceSet sourceSets.main      // 通用代码
            sourceSet sourceSets.client    // 客户端专用代码
        }
    }
}
```

**需求**:
- Minecraft 1.18+
- Fabric Loader 0.14+
- Fabric Loom 1.0+

**优势**:
- 防止客户端代码在服务器上运行导致崩溃
- 更清晰的代码组织结构
- IDE 更好的代码提示和错误检测

---

## Fabric Loom 基础

### Loom 是什么？
Fabric Loom 是一个 Gradle 插件，专门用于 Fabric 模组开发。它是**版本无关**的，支持所有 Minecraft 版本，包括快照版本和非官方支持的版本。

### Loom 自动处理的工作
1. **下载 Minecraft**: 从官方渠道下载客户端和服务器 jar
2. **Jar 合并**: 合并客户端和服务器 jar，生成带有 `@Environment` 注释的合并 jar
3. **映射处理**: 下载并应用映射（Mojang Mappings）
4. **重映射**: 使用 Tiny Remapper 进行代码重映射
5. **资源下载**: 自动下载 Minecraft 游戏资源
6. **Maven 配置**: 自动添加 Fabric、Mojang 和 Maven Central 仓库

### 依赖配置选项
- `minecraft`: 定义 Minecraft 版本
- `mappings`: 定义映射类型
- `modImplementation`: 模组依赖（运行时和编译时）
- `modApi`: 模组 API 依赖（会传递给依赖该模组的其他模组）
- `modRuntime`: 仅运行时的模组依赖
- `include`: jar-in-jar 打包（将依赖嵌入到模组 jar 中）

### 缓存位置
- **全局缓存**: `${GRADLE_HOME}/caches/fabric-loom`
- **项目缓存**: `.gradle/loom-cache`
- **构建缓存**: `build/loom-cache`

---

## 客户端开发核心API

### 1. 入口点（Entrypoints）

#### 客户端初始化
```java
// src/client/java/com/mcclient/McclientClient.java
package com.mcclient;

import net.fabricmc.api.ClientModInitializer;

public class McclientClient implements ClientModInitializer {
    @Override
    public void onInitializeClient() {
        // 客户端初始化代码
        System.out.println("客户端模组已加载!");
    }
}
```

#### 通用初始化
```java
// src/main/java/com/mcclient/Mcclient.java
package com.mcclient;

import net.fabricmc.api.ModInitializer;

public class Mcclient implements ModInitializer {
    @Override
    public void onInitialize() {
        // 通用初始化代码（客户端和服务器都会运行）
        System.out.println("模组已加载!");
    }
}
```

### 2. 事件系统

Fabric API 提供了丰富的事件回调系统：

#### 客户端生命周期事件
```java
import net.fabricmc.fabric.api.client.event.lifecycle.v1.ClientLifecycleEvents;

// 客户端启动完成
ClientLifecycleEvents.CLIENT_STARTED.register(client -> {
    // 客户端已启动
});

// 客户端停止
ClientLifecycleEvents.CLIENT_STOPPING.register(client -> {
    // 客户端即将停止
});
```

#### 客户端 Tick 事件
```java
import net.fabricmc.fabric.api.client.event.lifecycle.v1.ClientTickEvents;

// 客户端每帧开始
ClientTickEvents.START_CLIENT_TICK.register(client -> {
    // 每帧开始时执行
});

// 客户端每帧结束
ClientTickEvents.END_CLIENT_TICK.register(client -> {
    // 每帧结束时执行
});

// 世界每帧开始
ClientTickEvents.START_WORLD_TICK.register(world -> {
    // 世界每帧开始
});
```

#### 玩家交互事件
```java
import net.fabricmc.fabric.api.event.player.AttackBlockCallback;
import net.fabricmc.fabric.api.event.player.AttackEntityCallback;
import net.fabricmc.fabric.api.event.player.UseBlockCallback;
import net.fabricmc.fabric.api.event.player.UseItemCallback;

// 攻击方块
AttackBlockCallback.EVENT.register((player, world, hand, pos, direction) -> {
    return ActionResult.PASS; // PASS = 继续, SUCCESS = 成功并取消, FAIL = 失败
});

// 攻击实体
AttackEntityCallback.EVENT.register((player, world, hand, entity, hitResult) -> {
    return ActionResult.PASS;
});

// 使用方块
UseBlockCallback.EVENT.register((player, world, hand, hitResult) -> {
    return ActionResult.PASS;
});

// 使用物品
UseItemCallback.EVENT.register((player, world, hand) -> {
    return TypedActionResult.pass(player.getStackInHand(hand));
});
```

### 3. 按键绑定（KeyBinding）

```java
import net.fabricmc.fabric.api.client.keybinding.v1.KeyBindingHelper;
import net.minecraft.client.option.KeyBinding;
import net.minecraft.client.util.InputUtil;
import org.lwjgl.glfw.GLFW;

public class McclientClient implements ClientModInitializer {
    private static KeyBinding exampleKey;
    
    @Override
    public void onInitializeClient() {
        // 注册按键
        exampleKey = KeyBindingHelper.registerKeyBinding(new KeyBinding(
            "key.mcclient.example",           // 翻译键
            InputUtil.Type.KEYSYM,            // 输入类型
            GLFW.GLFW_KEY_R,                  // 默认按键（R键）
            "category.mcclient.keybindings"   // 按键类别
        ));
        
        // 监听按键
        ClientTickEvents.END_CLIENT_TICK.register(client -> {
            while (exampleKey.wasPressed()) {
                // 按键被按下时执行
                client.player.sendMessage(Text.literal("按键被按下!"));
            }
        });
    }
}
```

### 4. HUD 和屏幕渲染

#### HUD 渲染回调
```java
import net.fabricmc.fabric.api.client.rendering.v1.HudRenderCallback;
import net.minecraft.client.gui.DrawContext;

public class McclientClient implements ClientModInitializer {
    @Override
    public void onInitializeClient() {
        HudRenderCallback.EVENT.register((drawContext, tickDelta) -> {
            // 在 HUD 上渲染自定义内容
            int x = 10;
            int y = 10;
            drawContext.drawText(
                client.textRenderer,
                "自定义文本",
                x, y,
                0xFFFFFF, // 颜色
                true      // 阴影
            );
        });
    }
}
```

#### 自定义屏幕
```java
import net.minecraft.client.gui.screen.Screen;
import net.minecraft.text.Text;

public class CustomScreen extends Screen {
    public CustomScreen() {
        super(Text.literal("自定义屏幕"));
    }
    
    @Override
    protected void init() {
        super.init();
        // 添加按钮和控件
    }
    
    @Override
    public void render(DrawContext context, int mouseX, int mouseY, float delta) {
        this.renderBackground(context);
        super.render(context, mouseX, mouseY, delta);
        // 自定义渲染
    }
}

// 打开屏幕
client.setScreen(new CustomScreen());
```

### 5. 网络通信

#### 客户端网络处理
```java
import net.fabricmc.fabric.api.client.networking.v1.ClientPlayNetworking;
import net.minecraft.network.PacketByteBuf;
import net.minecraft.util.Identifier;

// 注册接收器
ClientPlayNetworking.registerGlobalReceiver(
    new Identifier("mcclient", "example_packet"),
    (client, handler, buf, responseSender) -> {
        // 读取数据
        String message = buf.readString();
        
        // 必须在主线程执行游戏逻辑
        client.execute(() -> {
            // 处理数据
        });
    }
);

// 发送数据包到服务器
PacketByteBuf buf = PacketByteBufs.create();
buf.writeString("Hello Server!");
ClientPlayNetworking.send(new Identifier("mcclient", "example_packet"), buf);
```

### 6. 资源和纹理

#### 注册自定义纹理
```java
// 纹理文件位置: src/main/resources/assets/mcclient/textures/...
Identifier textureId = new Identifier("mcclient", "textures/custom_texture.png");
```

#### 渲染层设置
```java
import net.fabricmc.fabric.api.blockrenderlayer.v1.BlockRenderLayerMap;
import net.minecraft.client.render.RenderLayer;

BlockRenderLayerMap.INSTANCE.putBlock(CUSTOM_BLOCK, RenderLayer.getCutout());
// RenderLayer 选项: getSolid(), getCutout(), getCutoutMipped(), getTranslucent()
```

### 7. 实体渲染

#### 注册实体渲染器
```java
import net.fabricmc.fabric.api.client.rendering.v1.EntityRendererRegistry;

EntityRendererRegistry.register(CUSTOM_ENTITY_TYPE, CustomEntityRenderer::new);
```

### 8. 粒子效果

#### 注册粒子
```java
import net.fabricmc.fabric.api.client.particle.v1.ParticleFactoryRegistry;

ParticleFactoryRegistry.getInstance().register(CUSTOM_PARTICLE, CustomParticle.Factory::new);
```

### 9. 模型加载

#### 模型提供者
```java
import net.fabricmc.fabric.api.client.model.loading.v1.ModelLoadingPlugin;

ModelLoadingPlugin.register(pluginContext -> {
    pluginContext.addModels(new Identifier("mcclient", "custom_model"));
});
```

### 10. 配置屏幕（ModMenu 集成）

如果使用 ModMenu，可以添加配置屏幕：

```gradle
// build.gradle
dependencies {
    modImplementation "com.terraformersmc:modmenu:版本号"
}
```

```java
import com.terraformersmc.modmenu.api.ConfigScreenFactory;
import com.terraformersmc.modmenu.api.ModMenuApi;

public class ModMenuIntegration implements ModMenuApi {
    @Override
    public ConfigScreenFactory<?> getModConfigScreenFactory() {
        return parent -> new CustomConfigScreen(parent);
    }
}
```

---

## 常用开发任务

### Gradle 任务

```bash
# 启动客户端（开发测试）
./gradlew runClient

# 启动服务器
./gradlew runServer

# 构建模组
./gradlew build

# 生成反编译源代码
./gradlew genSources

# 重映射 jar（生成可发布的模组）
./gradlew remapJar

# 清理并重新下载依赖
./gradlew build --refresh-dependencies

# 下载游戏资源
./gradlew downloadAssets
```

### IntelliJ IDEA 配置

#### 启动配置
Loom 会自动生成 IDEA 启动配置，在右上角下拉菜单选择：
- **Minecraft Client**: 启动客户端
- **Minecraft Server**: 启动服务器

#### 启用热交换（Hot Swap）
在 VM 参数中添加：
```
-XX:+AllowEnhancedClassRedefinition
```

使用 JetBrains Runtime 可以获得更强大的热交换功能。

#### Mixin 热交换
添加 javaagent 参数：
```
-javaagent:path/to/mixin-agent.jar
```

### 调试技巧

1. **断点调试**: 在 IDEA 中设置断点，使用 Debug 模式启动
2. **日志输出**: 使用 `LOGGER` 而不是 `System.out.println()`
   ```java
   import org.slf4j.Logger;
   import org.slf4j.LoggerFactory;
   
   public class Mcclient {
       public static final Logger LOGGER = LoggerFactory.getLogger("mcclient");
       
       public void someMethod() {
           LOGGER.info("信息日志");
           LOGGER.warn("警告日志");
           LOGGER.error("错误日志");
       }
   }
   ```

3. **查看游戏日志**: 日志文件位于 `run/logs/latest.log`

---

## 重要注意事项

### 1. 版本兼容性
- **Minecraft 1.21.11** 是一个相对较新的版本
- 官方 Fabric 文档主要基于 1.21.8 编写
- Fabric Loom 设计为版本无关，理论上支持所有版本
- 如果遇到问题，检查 Fabric API 和 Loader 的版本兼容性

### 2. Mojang Mappings 使用注意
- **许可证限制**: Mojang Mappings 仅供开发使用，不能用于反向工程
- **命名差异**: 与 Yarn 映射的命名不同，参考其他教程时需注意
- **自动转换**: 开发时使用 Mojang 名称，打包后会自动转换为中间名

### 3. 客户端 vs 服务器代码
- 使用 `splitEnvironmentSourceSets()` 明确分离客户端和服务器代码
- 客户端专用类放在 `src/client/java/` 目录
- 服务器会崩溃如果加载了客户端专用代码
- 使用 `@Environment(EnvType.CLIENT)` 注解标记客户端专用代码（如果不使用分离源集）

### 4. Mixin 使用
您的项目已配置 Mixin：
- **通用 Mixin**: `src/main/resources/mcclient.mixins.json`
- **客户端 Mixin**: `src/client/resources/mcclient.client.mixins.json`

Mixin 用于修改原版 Minecraft 代码行为，但要谨慎使用，可能与其他模组冲突。

### 5. 依赖管理
- 使用 `modImplementation` 而不是 `implementation` 来添加模组依赖
- 使用 `include` 将依赖打包进模组（jar-in-jar）
- 检查依赖的许可证和兼容性

### 6. 性能考虑
- 避免在每帧回调中执行耗时操作
- 使用异步任务处理复杂计算
- 缓存频繁访问的数据

### 7. 多人游戏兼容性
- 即使是客户端模组，也要考虑多人游戏环境
- 不要发送未知的数据包到服务器（会被服务器拒绝）
- 测试在原版服务器上的行为

---

## 常见 Fabric API 模块

Fabric API 包含多个模块，您可以根据需要使用：

- `fabric-api-base`: 基础 API
- `fabric-block-api-v1`: 方块 API
- `fabric-item-api-v1`: 物品 API
- `fabric-entity-events-v1`: 实体事件
- `fabric-lifecycle-events-v1`: 生命周期事件
- `fabric-networking-api-v1`: 网络 API
- `fabric-rendering-v1`: 渲染 API
- `fabric-resource-loader-v0`: 资源加载
- `fabric-key-binding-api-v1`: 按键绑定
- `fabric-command-api-v2`: 命令 API
- `fabric-screen-api-v1`: 屏幕 API
- `fabric-registry-sync-v0`: 注册表同步

完整的模块列表可以在 Fabric API 的 GitHub 仓库中找到。

---

## 有用的资源链接

- **Fabric 官方文档**: https://docs.fabricmc.net/
- **Fabric API GitHub**: https://github.com/FabricMC/fabric
- **Fabric Wiki**: https://wiki.fabricmc.net/
- **Fabric Discord**: https://discord.gg/v6v4pMv
- **Fabric Maven 仓库**: https://maven.fabricmc.net/

---

## 下一步建议

1. **熟悉项目结构**: 查看 `mcclient-template` 中的现有代码
2. **运行测试**: 执行 `./gradlew runClient` 确保环境配置正确
3. **阅读示例**: 查看 Fabric 官方示例模组
4. **实验 API**: 尝试使用不同的事件和回调
5. **查看源码**: 使用 `./gradlew genSources` 生成 Minecraft 源代码进行参考

---

*本文档基于 Fabric 1.21.x 系列版本整理，具体 API 可能因版本而异。*

