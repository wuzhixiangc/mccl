package com.mcclient;

import com.mcclient.gui.AimAssistSettingsScreen;
import com.mcclient.gui.CrystalPvpScreen;
import com.mcclient.gui.GravitySettingsScreen;
import com.mcclient.gui.KnockbackSettingsScreen;
import com.mcclient.gui.MacePvpScreen;
import com.mcclient.gui.OptionsScreen;
import com.mcclient.gui.SelfThrowScreen;
import com.mcclient.gui.SpeedSettingsScreen;
import com.mcclient.gui.TeleportScreen;
import com.mcclient.mixin.client.MinecraftAccessor;
import com.mojang.brigadier.arguments.DoubleArgumentType;
import com.mojang.brigadier.arguments.IntegerArgumentType;
import com.mojang.brigadier.arguments.StringArgumentType;
import net.fabricmc.api.ClientModInitializer;
import net.fabricmc.fabric.api.client.command.v2.ClientCommandManager;
import net.fabricmc.fabric.api.client.command.v2.ClientCommandRegistrationCallback;
import net.fabricmc.fabric.api.client.event.lifecycle.v1.ClientTickEvents;
import net.fabricmc.fabric.api.client.keybinding.v1.KeyBindingHelper;
import net.fabricmc.fabric.api.client.rendering.v1.HudRenderCallback;
import net.fabricmc.fabric.api.client.rendering.v1.world.WorldRenderEvents;
import net.minecraft.client.Minecraft;
import net.minecraft.client.KeyMapping;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.chat.Component;
import net.minecraft.world.level.block.Block;
import com.mojang.blaze3d.platform.InputConstants;
import net.minecraft.resources.Identifier;
import org.lwjgl.glfw.GLFW;

import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;

public class McclientClient implements ClientModInitializer {
	private static final KeyMapping.Category MCCLIENT_CATEGORY = 
		KeyMapping.Category.register(Identifier.parse("mcclient:controls"));
	private static final String DEBUG_LOG_PATH = "/Users/wuzhixiang/mccl/.cursor/debug-b8d07d.log";
	
	private static KeyMapping openKnockbackSettingsKey;
	private static KeyMapping openTeleportKey;
	private static KeyMapping openGravitySettingsKey;
	private static KeyMapping openSpeedSettingsKey;
	private static KeyMapping openAimAssistSettingsKey;
	private static KeyMapping openCrystalPvpKey;
	private static KeyMapping cycleExtremeCrystalPvpKey;
	private static KeyMapping openMacePvpKey;
	private static KeyMapping openSelfThrowKey;
	private static KeyMapping quickSelfThrowKey;
	private static KeyMapping quickUseKey;
	private static KeyMapping toggleFreecamKey;
	private static KeyMapping toggleHudKey;
	private static KeyMapping openOptionsKey;
	private static KeyMapping panicKey;

	private static boolean stealthMode = false;
	private static boolean mcclientHudVisible = true;
	private static boolean savedHideGui = false;
	private static boolean savedGravity, savedSpeed, savedAim, savedCrystal, savedMace, savedThrow;
	private static boolean savedFreecam, savedFullbright, savedNoFov, savedStructure, savedSeedCrack;
	private static boolean savedElytra, savedBlockFinder, savedBoatNav, savedPlayerFinder, savedChunkVer, savedSocratic;
	
	@Override
	public void onInitializeClient() {
		Mcclient.LOGGER.info("击退控制模组客户端初始化...");
		// #region agent log
		debugPlacementLog("H0,H1", "McclientClient.onInitializeClient", "mcclient initialized", "\"version\":\"extreme-debug\"");
		// #endregion
		
		// 注册按键绑定
		registerKeyBindings();
		
		// 注册按键监听
		registerKeyListeners();
		
		// 注册 HUD 渲染
		registerHudRenderer();
		
		// 注册世界渲染事件（方块搜索高亮）
		WorldRenderEvents.BEFORE_DEBUG_RENDER.register(context -> {
			if (!stealthMode) {
				BlockFinderManager.getInstance().render(context);
			}
		});
		
		// 注册 /blockfinder 客户端命令
		registerBlockFinderCommands();
		
		// 注册 /autoboat 客户端命令
		registerAutoBoatCommands();

		// 注册 /cpvpdashca 客户端命令
		registerCpvpDashCaCommands();

		// 注册 /bot 客户端命令
		FabricBotcBridgeServer.getInstance().start();
		BotCommandRegistrar.register();

		// 注册 /xbot 客户端命令，并在被启动的 xbot 客户端内打开控制端口
		XBotControlServer.getInstance().startIfConfigured();
		XBotCommandRegistrar.register();
		
		Mcclient.LOGGER.info("mcclient 模组已加载! O=击退 H=传送 G=重力 J=速度 K=瞄准 L=水晶 Z=重锤 I=投掷界面 Y=立即投掷 B=右键 U=灵魂 ==隐藏框 R=选项");
	}
	
	/**
	 * 注册按键绑定
	 */
	private void registerKeyBindings() {
		openKnockbackSettingsKey = KeyBindingHelper.registerKeyBinding(new KeyMapping(
			"key.mcclient.open_knockback_settings",
			InputConstants.Type.KEYSYM,
			GLFW.GLFW_KEY_O,
			MCCLIENT_CATEGORY
		));
		
		openTeleportKey = KeyBindingHelper.registerKeyBinding(new KeyMapping(
			"key.mcclient.open_teleport",
			InputConstants.Type.KEYSYM,
			GLFW.GLFW_KEY_H,
			MCCLIENT_CATEGORY
		));
		
		openGravitySettingsKey = KeyBindingHelper.registerKeyBinding(new KeyMapping(
			"key.mcclient.open_gravity_settings",
			InputConstants.Type.KEYSYM,
			GLFW.GLFW_KEY_G,
			MCCLIENT_CATEGORY
		));
		
		openSpeedSettingsKey = KeyBindingHelper.registerKeyBinding(new KeyMapping(
			"key.mcclient.open_speed_settings",
			InputConstants.Type.KEYSYM,
			GLFW.GLFW_KEY_J,
			MCCLIENT_CATEGORY
		));
		
		openAimAssistSettingsKey = KeyBindingHelper.registerKeyBinding(new KeyMapping(
			"key.mcclient.open_aim_assist_settings",
			InputConstants.Type.KEYSYM,
			GLFW.GLFW_KEY_K,
			MCCLIENT_CATEGORY
		));
		
		openCrystalPvpKey = KeyBindingHelper.registerKeyBinding(new KeyMapping(
			"key.mcclient.open_crystal_pvp",
			InputConstants.Type.KEYSYM,
			GLFW.GLFW_KEY_L,
			MCCLIENT_CATEGORY
		));

		cycleExtremeCrystalPvpKey = KeyBindingHelper.registerKeyBinding(new KeyMapping(
			"key.mcclient.cycle_extreme_crystal_pvp",
			InputConstants.Type.KEYSYM,
			GLFW.GLFW_KEY_SEMICOLON,
			MCCLIENT_CATEGORY
		));

		openMacePvpKey = KeyBindingHelper.registerKeyBinding(new KeyMapping(
			"key.mcclient.open_mace_pvp",
			InputConstants.Type.KEYSYM,
			GLFW.GLFW_KEY_Z,
			MCCLIENT_CATEGORY
		));

		openSelfThrowKey = KeyBindingHelper.registerKeyBinding(new KeyMapping(
			"key.mcclient.open_self_throw",
			InputConstants.Type.KEYSYM,
			GLFW.GLFW_KEY_I,
			MCCLIENT_CATEGORY
		));

		quickSelfThrowKey = KeyBindingHelper.registerKeyBinding(new KeyMapping(
			"key.mcclient.quick_self_throw",
			InputConstants.Type.KEYSYM,
			GLFW.GLFW_KEY_Y,
			MCCLIENT_CATEGORY
		));

		quickUseKey = KeyBindingHelper.registerKeyBinding(new KeyMapping(
			"key.mcclient.quick_use",
			InputConstants.Type.KEYSYM,
			GLFW.GLFW_KEY_B,
			MCCLIENT_CATEGORY
		));
		
		toggleFreecamKey = KeyBindingHelper.registerKeyBinding(new KeyMapping(
			"key.mcclient.toggle_freecam",
			InputConstants.Type.KEYSYM,
			GLFW.GLFW_KEY_U,
			MCCLIENT_CATEGORY
		));

		toggleHudKey = KeyBindingHelper.registerKeyBinding(new KeyMapping(
			"key.mcclient.toggle_hud",
			InputConstants.Type.KEYSYM,
			GLFW.GLFW_KEY_EQUAL,
			MCCLIENT_CATEGORY
		));
		
		openOptionsKey = KeyBindingHelper.registerKeyBinding(new KeyMapping(
			"key.mcclient.open_options",
			InputConstants.Type.KEYSYM,
			GLFW.GLFW_KEY_R,
			MCCLIENT_CATEGORY
		));
		
		panicKey = KeyBindingHelper.registerKeyBinding(new KeyMapping(
			"key.mcclient.panic",
			InputConstants.Type.KEYSYM,
			GLFW.GLFW_KEY_0,
			MCCLIENT_CATEGORY
		));
	}
	
	private void registerBlockFinderCommands() {
		ClientCommandRegistrationCallback.EVENT.register((dispatcher, registryAccess) -> {
			dispatcher.register(ClientCommandManager.literal("blockfinder")
				.then(ClientCommandManager.literal("set")
					.then(ClientCommandManager.argument("block_id", StringArgumentType.string())
						.suggests((ctx, builder) -> {
							String remaining = builder.getRemaining().toLowerCase();
							BuiltInRegistries.BLOCK.keySet().stream()
								.map(Identifier::toString)
								.filter(s -> s.contains(remaining))
								.sorted()
								.limit(20)
								.forEach(builder::suggest);
							return builder.buildFuture();
						})
						.executes(ctx -> {
							String id = StringArgumentType.getString(ctx, "block_id");
							Block block = BlockFinderManager.resolveBlock(id);
							if (block == null) {
								ctx.getSource().sendError(Component.literal("§c未找到方块: " + id));
								return 0;
							}
							BlockFinderManager mgr = BlockFinderManager.getInstance();
							if (!mgr.isEnabled()) mgr.setEnabled(true);
							mgr.setTarget(block);
							ctx.getSource().sendFeedback(Component.literal("§a已设置搜索目标: " + id));
							return 1;
						})))
				.then(ClientCommandManager.literal("add")
					.then(ClientCommandManager.argument("block_id", StringArgumentType.string())
						.suggests((ctx, builder) -> {
							String remaining = builder.getRemaining().toLowerCase();
							BuiltInRegistries.BLOCK.keySet().stream()
								.map(Identifier::toString)
								.filter(s -> s.contains(remaining))
								.sorted()
								.limit(20)
								.forEach(builder::suggest);
							return builder.buildFuture();
						})
						.executes(ctx -> {
							String id = StringArgumentType.getString(ctx, "block_id");
							Block block = BlockFinderManager.resolveBlock(id);
							if (block == null) {
								ctx.getSource().sendError(Component.literal("§c未找到方块: " + id));
								return 0;
							}
							BlockFinderManager mgr = BlockFinderManager.getInstance();
							if (!mgr.isEnabled()) mgr.setEnabled(true);
							mgr.addTarget(block);
							ctx.getSource().sendFeedback(Component.literal(
								"§a已添加搜索目标: " + id + " §7(共" + mgr.getTargetBlocks().size() + "种)"));
							return 1;
						})))
				.then(ClientCommandManager.literal("clear")
					.executes(ctx -> {
						BlockFinderManager.getInstance().clearTargets();
						ctx.getSource().sendFeedback(Component.literal("§e已清除所有搜索目标"));
						return 1;
					}))
				.then(ClientCommandManager.literal("list")
					.executes(ctx -> {
						BlockFinderManager mgr = BlockFinderManager.getInstance();
						String names = mgr.getTargetNames();
						ctx.getSource().sendFeedback(Component.literal("§7当前搜索目标: §f" + names));
						return 1;
					}))
			);
		});
	}
	
	private void registerAutoBoatCommands() {
		ClientCommandRegistrationCallback.EVENT.register((dispatcher, registryAccess) -> {
			dispatcher.register(ClientCommandManager.literal("autoboat")
				.then(ClientCommandManager.literal("setpos")
					.then(ClientCommandManager.argument("x", IntegerArgumentType.integer())
						.then(ClientCommandManager.argument("y", IntegerArgumentType.integer())
							.then(ClientCommandManager.argument("z", IntegerArgumentType.integer())
								.executes(ctx -> {
									int x = IntegerArgumentType.getInteger(ctx, "x");
									int z = IntegerArgumentType.getInteger(ctx, "z");
									BoatNavigationManager nav = BoatNavigationManager.getInstance();
									nav.setTargetPos(x, z);
									if (!nav.isEnabled()) nav.toggleEnabled();
									ctx.getSource().sendFeedback(Component.literal(
										String.format("§a自动船目标已设置: (%d, %d)", x, z)));
									return 1;
								})))))
				.then(ClientCommandManager.literal("clear")
					.executes(ctx -> {
						BoatNavigationManager nav = BoatNavigationManager.getInstance();
						nav.clearTargetPos();
						ctx.getSource().sendFeedback(Component.literal("§e已清除目标，模式: 远离出生点"));
						return 1;
					}))
				.then(ClientCommandManager.literal("status")
					.executes(ctx -> {
						BoatNavigationManager nav = BoatNavigationManager.getInstance();
						String status;
						if (!nav.isEnabled()) {
							status = "§7自动船: §c关闭";
						} else if (nav.hasTargetPos()) {
							status = String.format("§7自动船: §a航向 (%d, %d)", nav.getTargetX(), nav.getTargetZ());
						} else {
							status = "§7自动船: §a远离出生点";
						}
						if (nav.isStopOnStructure()) {
							StructureFinder sf = StructureFinder.getInstance();
							status += " §7| 结构停船: §a" + sf.getSelectedType().displayName;
						}
						ctx.getSource().sendFeedback(Component.literal(status));
						return 1;
					}))
				.then(ClientCommandManager.literal("structure")
					.executes(ctx -> {
						BoatNavigationManager nav = BoatNavigationManager.getInstance();
						boolean newVal = !nav.isStopOnStructure();
						nav.setStopOnStructure(newVal);
						if (newVal) {
							StructureFinder sf = StructureFinder.getInstance();
							if (!sf.isEnabled()) sf.setEnabled(true);
							ctx.getSource().sendFeedback(Component.literal(
								"§a结构停船已开启 §7(当前: " + sf.getSelectedType().displayName + ")"));
						} else {
							ctx.getSource().sendFeedback(Component.literal("§e结构停船已关闭"));
						}
						return 1;
					})
					.then(ClientCommandManager.argument("type", StringArgumentType.word())
						.suggests((ctx, builder) -> {
							for (StructureFinder.StructureType t : StructureFinder.StructureType.values()) {
								builder.suggest(t.name().toLowerCase());
							}
							return builder.buildFuture();
						})
						.executes(ctx -> {
							String typeName = StringArgumentType.getString(ctx, "type").toUpperCase();
							StructureFinder.StructureType found = null;
							for (StructureFinder.StructureType t : StructureFinder.StructureType.values()) {
								if (t.name().equals(typeName)) {
									found = t;
									break;
								}
							}
							if (found == null) {
								ctx.getSource().sendFeedback(Component.literal("§c未知结构类型: " + typeName));
								return 0;
							}
							StructureFinder sf = StructureFinder.getInstance();
							sf.setSelectedType(found);
							if (!sf.isEnabled()) sf.setEnabled(true);
							BoatNavigationManager nav = BoatNavigationManager.getInstance();
							nav.setStopOnStructure(true);
							ctx.getSource().sendFeedback(Component.literal(
								"§a结构停船已开启 §7(搜索: " + found.displayName + ")"));
							return 1;
						})))
			);
		});
	}

	private void registerCpvpDashCaCommands() {
		ClientCommandRegistrationCallback.EVENT.register((dispatcher, registryAccess) -> {
			dispatcher.register(ClientCommandManager.literal("cpvpdashca")
				.then(ClientCommandManager.literal("speed")
					.executes(ctx -> {
						double speed = CrystalPvpManager.getInstance().getDashCaSpeed();
						ctx.getSource().sendFeedback(Component.literal(
							String.format("§dDashCA speed: §f%.2f §7(每tick最大移动格数)", speed)));
						return 1;
					})
					.then(ClientCommandManager.argument("amount", DoubleArgumentType.doubleArg(0.25, 10.0))
						.executes(ctx -> {
							double amount = DoubleArgumentType.getDouble(ctx, "amount");
							CrystalPvpManager.getInstance().setDashCaSpeed(amount);
							ctx.getSource().sendFeedback(Component.literal(
								String.format("§aDashCA speed 已设置为 %.2f §7(每tick最大移动格数, 单包仍小步防回弹)", CrystalPvpManager.getInstance().getDashCaSpeed())));
							return 1;
						})))
				.then(ClientCommandManager.literal("avg")
					.executes(ctx -> {
						double avg = CrystalPvpManager.getInstance().getDashCaAverageSpeed();
						ctx.getSource().sendFeedback(Component.literal(
							String.format("§dDashCA avg: §f%.2f §7(0=关闭随机平均速度)", avg)));
						return 1;
					})
					.then(ClientCommandManager.argument("amount", DoubleArgumentType.doubleArg(0.0, 10.0))
						.executes(ctx -> {
							double amount = DoubleArgumentType.getDouble(ctx, "amount");
							CrystalPvpManager.getInstance().setDashCaAverageSpeed(amount);
							ctx.getSource().sendFeedback(Component.literal(
								String.format("§aDashCA avg 已设置为 %.2f §7(0=关闭, 实际速度会大幅波动)", CrystalPvpManager.getInstance().getDashCaAverageSpeed())));
							return 1;
						})))
				.then(ClientCommandManager.literal("time")
					.executes(ctx -> {
						int ticks = CrystalPvpManager.getInstance().getDashCaMinTravelTicks();
						ctx.getSource().sendFeedback(Component.literal(
							String.format("§dDashCA time: §f%d tick §7(0=关闭最短到达时间)", ticks)));
						return 1;
					})
					.then(ClientCommandManager.argument("amount", IntegerArgumentType.integer(0, 200))
						.executes(ctx -> {
							int amount = IntegerArgumentType.getInteger(ctx, "amount");
							CrystalPvpManager.getInstance().setDashCaMinTravelTicks(amount);
							ctx.getSource().sendFeedback(Component.literal(
								String.format("§aDashCA time 已设置为 %d tick §7(按剩余距离限制速度)", CrystalPvpManager.getInstance().getDashCaMinTravelTicks())));
							return 1;
						})))
				.then(ClientCommandManager.literal("scramble")
					.executes(ctx -> {
						boolean enabled = CrystalPvpManager.getInstance().isDashCaScramble();
						ctx.getSource().sendFeedback(Component.literal(
							"§dDashCA scramble: §f" + (enabled ? "on" : "off")));
						return 1;
					})
					.then(ClientCommandManager.argument("state", StringArgumentType.word())
						.executes(ctx -> {
							String state = StringArgumentType.getString(ctx, "state").toLowerCase();
							if (!state.equals("on") && !state.equals("off")) {
								ctx.getSource().sendFeedback(Component.literal("§c用法: /cpvpdashca scramble <on/off>"));
								return 0;
							}
							CrystalPvpManager.getInstance().setDashCaScramble(state.equals("on"));
							ctx.getSource().sendFeedback(Component.literal(
								"§aDashCA scramble 已设置为 " + (CrystalPvpManager.getInstance().isDashCaScramble() ? "on" : "off")));
							return 1;
						}))));
		});
	}
	
	private void registerKeyListeners() {
		ClientTickEvents.END_CLIENT_TICK.register(client -> {
			while (openKnockbackSettingsKey.consumeClick()) {
				if (client.screen == null) {
					client.setScreen(new KnockbackSettingsScreen(null));
				}
			}
			while (openTeleportKey.consumeClick()) {
				if (client.screen == null) {
					client.setScreen(new TeleportScreen(null));
				}
			}
			while (openGravitySettingsKey.consumeClick()) {
				if (client.screen == null) {
					client.setScreen(new GravitySettingsScreen(null));
				}
			}
			while (openSpeedSettingsKey.consumeClick()) {
				if (client.screen == null) {
					client.setScreen(new SpeedSettingsScreen(null));
				}
			}
			while (openAimAssistSettingsKey.consumeClick()) {
				if (client.screen == null) {
					client.setScreen(new AimAssistSettingsScreen(null));
				}
			}
			while (openCrystalPvpKey.consumeClick()) {
				if (client.screen == null) {
					client.setScreen(new CrystalPvpScreen(null));
				}
			}
			while (cycleExtremeCrystalPvpKey.consumeClick()) {
				String mode = CrystalPvpManager.getInstance().cycleExtremeMode();
				// #region agent log
				debugPlacementLog("H0,H1,H2", "McclientClient.registerKeyListeners", "semicolon extreme key consumed",
					"\"mode\":\"" + jsonEscape(mode) + "\"");
				// #endregion
				if (client.player != null) {
					client.player.displayClientMessage(Component.literal("§d离谱CPVP: §f" + mode), true);
				}
			}
			while (openMacePvpKey.consumeClick()) {
				if (client.screen == null) {
					client.setScreen(new MacePvpScreen(null));
				}
			}
			while (openSelfThrowKey.consumeClick()) {
				if (client.screen == null) {
					client.setScreen(new SelfThrowScreen(null));
				}
			}
			while (quickSelfThrowKey.consumeClick()) {
				if (client.screen == null) {
					SelfThrowManager.getInstance().launch();
				}
			}
			while (quickUseKey.consumeClick()) {
				if (client.screen == null && client.player != null) {
					((MinecraftAccessor) client).mcclient$startUseItem();
				}
			}
			while (toggleFreecamKey.consumeClick()) {
				FreecamManager.getInstance().toggle();
			}
			while (toggleHudKey.consumeClick()) {
				mcclientHudVisible = !mcclientHudVisible;
			}
			while (openOptionsKey.consumeClick()) {
				if (client.screen == null) {
					client.setScreen(new OptionsScreen(null));
				}
			}
			while (panicKey.consumeClick()) {
				toggleStealthMode(client);
			}
			
			if (stealthMode) return;
			
			FreecamManager.getInstance().tick();
			AimAssistManager.getInstance().tick();
			CrystalPvpManager.getInstance().tick();
			MacePvpManager.getInstance().tick();
			SelfThrowManager.getInstance().tick();
			StructureFinder.getInstance().tick();
			SeedCracker.getInstance().tick();
			ElytraSwapManager.getInstance().tick();
			BlockFinderManager.getInstance().tick();
			BoatNavigationManager.getInstance().tick();
			PlayerFinderManager.getInstance().tick();
			ChunkVersionDetector.getInstance().tick();
			BotManager.getInstance().tick();
		});
	}

	private static void debugPlacementLog(String hypothesisId, String location, String message, String dataJson) {
		if (!Boolean.getBoolean("mcclient.debugPlacement")) return;
		try {
			Path path = Path.of(DEBUG_LOG_PATH);
			Files.createDirectories(path.getParent());
			String payload = String.format(
				"{\"sessionId\":\"b8d07d\",\"runId\":\"placement-bootstrap\",\"hypothesisId\":\"%s\",\"location\":\"%s\",\"message\":\"%s\",\"data\":{%s},\"timestamp\":%d}%n",
				jsonEscape(hypothesisId), jsonEscape(location), jsonEscape(message), dataJson, System.currentTimeMillis());
			Files.writeString(path, payload, StandardOpenOption.CREATE, StandardOpenOption.APPEND);
		} catch (Exception ignored) {
		}
	}

	private static String jsonEscape(String value) {
		return value == null ? "" : value.replace("\\", "\\\\").replace("\"", "\\\"");
	}
	
	/**
	 * 注册 HUD 渲染器 - 显示当前击退设置
	 */
	private static void toggleStealthMode(Minecraft mc) {
		if (!stealthMode) {
			savedGravity = GravityManager.getInstance().isEnabled();
			savedSpeed = SpeedManager.getInstance().isEnabled();
			savedAim = AimAssistManager.getInstance().isEnabled();
			savedCrystal = CrystalPvpManager.getInstance().isEnabled();
			savedMace = MacePvpManager.getInstance().isEnabled();
			savedThrow = SelfThrowManager.getInstance().isEnabled();
			savedFreecam = FreecamManager.getInstance().isEnabled();
			savedFullbright = OptionsManager.getInstance().isFullbright();
			savedNoFov = OptionsManager.getInstance().isNoFovEffect();
			savedStructure = StructureFinder.getInstance().isEnabled();
			savedSeedCrack = SeedCracker.getInstance().isEnabled();
			savedElytra = ElytraSwapManager.getInstance().isEnabled();
			savedBlockFinder = BlockFinderManager.getInstance().isEnabled();
			savedBoatNav = BoatNavigationManager.getInstance().isEnabled();
			savedPlayerFinder = PlayerFinderManager.getInstance().isEnabled();
			savedChunkVer = ChunkVersionDetector.getInstance().isEnabled();
			savedSocratic = SocraticManager.getInstance().isEnabled();

			if (savedGravity) GravityManager.getInstance().toggleEnabled();
			if (savedSpeed) SpeedManager.getInstance().toggleEnabled();
			if (savedAim) AimAssistManager.getInstance().toggleEnabled();
			if (savedCrystal) CrystalPvpManager.getInstance().toggleEnabled();
			if (savedMace) MacePvpManager.getInstance().setEnabled(false);
			if (savedThrow) SelfThrowManager.getInstance().setEnabled(false);
			if (savedFreecam) FreecamManager.getInstance().toggle();
			if (savedFullbright) OptionsManager.getInstance().toggleFullbright();
			if (savedNoFov) OptionsManager.getInstance().toggleNoFovEffect();
			if (savedStructure) StructureFinder.getInstance().setEnabled(false);
			if (savedSeedCrack) SeedCracker.getInstance().setEnabled(false);
			if (savedElytra) ElytraSwapManager.getInstance().setEnabled(false);
			if (savedBlockFinder) BlockFinderManager.getInstance().setEnabled(false);
			if (savedBoatNav) BoatNavigationManager.getInstance().setEnabled(false);
			if (savedPlayerFinder) PlayerFinderManager.getInstance().setEnabled(false);
			if (savedChunkVer) ChunkVersionDetector.getInstance().setEnabled(false);
			if (savedSocratic) SocraticManager.getInstance().setEnabled(false);

			stealthMode = true;
		} else {
			if (savedGravity) GravityManager.getInstance().toggleEnabled();
			if (savedSpeed) SpeedManager.getInstance().toggleEnabled();
			if (savedAim) AimAssistManager.getInstance().toggleEnabled();
			if (savedCrystal) CrystalPvpManager.getInstance().toggleEnabled();
			if (savedMace) MacePvpManager.getInstance().setEnabled(true);
			if (savedThrow) SelfThrowManager.getInstance().setEnabled(true);
			if (savedFreecam) FreecamManager.getInstance().toggle();
			if (savedFullbright) OptionsManager.getInstance().toggleFullbright();
			if (savedNoFov) OptionsManager.getInstance().toggleNoFovEffect();
			if (savedStructure) StructureFinder.getInstance().setEnabled(true);
			if (savedSeedCrack) SeedCracker.getInstance().setEnabled(true);
			if (savedElytra) ElytraSwapManager.getInstance().setEnabled(true);
			if (savedBlockFinder) BlockFinderManager.getInstance().setEnabled(true);
			if (savedBoatNav) BoatNavigationManager.getInstance().setEnabled(true);
			if (savedPlayerFinder) PlayerFinderManager.getInstance().setEnabled(true);
			if (savedChunkVer) ChunkVersionDetector.getInstance().setEnabled(true);
			if (savedSocratic) SocraticManager.getInstance().setEnabled(true);

			stealthMode = false;
		}
	}
	
	private void registerHudRenderer() {
		HudRenderCallback.EVENT.register((drawContext, tickDelta) -> {
			Minecraft client = Minecraft.getInstance();
			
			if (client.player == null || client.options.hideGui || stealthMode || !mcclientHudVisible) {
				return;
			}
			
			KnockbackManager kbManager = KnockbackManager.getInstance();
			GravityManager gravManager = GravityManager.getInstance();
			SpeedManager speedManager = SpeedManager.getInstance();
			AimAssistManager aimManager = AimAssistManager.getInstance();
			CrystalPvpManager crystalManager = CrystalPvpManager.getInstance();
			MacePvpManager maceManager = MacePvpManager.getInstance();
			SelfThrowManager throwManager = SelfThrowManager.getInstance();
			FreecamManager freecamManager = FreecamManager.getInstance();
			OptionsManager optionsManager = OptionsManager.getInstance();
			StructureFinder structureFinder = StructureFinder.getInstance();
			SeedCracker seedCracker = SeedCracker.getInstance();
			ElytraSwapManager elytraSwap = ElytraSwapManager.getInstance();
			BlockFinderManager blockFinder = BlockFinderManager.getInstance();
			BoatNavigationManager boatNav = BoatNavigationManager.getInstance();
			PlayerFinderManager playerFinder = PlayerFinderManager.getInstance();
			ChunkVersionDetector chunkVersion = ChunkVersionDetector.getInstance();
			
			int x = 10;
			int y = 10;
			int lineHeight = 12;
			
			String kbInfo = String.format("§7击退: H%.2fx V%.2fx", 
				kbManager.getHorizontalKnockback(), 
				kbManager.getVerticalKnockback());
			
			String gravStatus = gravManager.isEnabled() ? "§a" + gravManager.getFormattedGravity() : "§c关闭";
			String gravInfo = "§7重力: " + gravStatus;
			
			String speedStatus = speedManager.isEnabled()
				? "§a" + speedManager.getFormattedSpeed() + " §7[" + speedManager.getModeShort() + "]"
				: "§c关闭";
			String speedInfo = "§7速度: " + speedStatus;
			
			String aimStatus = aimManager.isEnabled() ? "§a" + aimManager.getFormattedStatus() : "§c关闭";
			String aimInfo = "§7瞄准: " + aimStatus;
			
			String crystalStatus = crystalManager.isEnabled() ? "§a" + crystalManager.getFormattedStatus() : "§c关闭";
			String crystalInfo = "§7水晶: " + crystalStatus;

			String maceStatus = maceManager.isEnabled() ? "§a" + maceManager.getFormattedStatus() : "§c关闭";
			String maceInfo = "§7重锤: " + maceStatus;

			String throwStatus = throwManager.isEnabled() ? "§a" + throwManager.getFormattedStatus() : "§c关闭";
			String throwInfo = "§7投掷: " + throwStatus;
			
			String freecamStatus = freecamManager.isEnabled() ? "§a" + freecamManager.getFormattedStatus() : "§c关闭";
			String freecamInfo = "§7灵魂: " + freecamStatus;
			
			String optionsInfo = "§7选项: " + optionsManager.getFormattedStatus();
			
			String structInfo = "§7结构: " + structureFinder.getFormattedStatus();
			
			String seedInfo = "§7种子: " + seedCracker.getFormattedStatus();
			
			String elytraInfo = "§7鞘翅: " + elytraSwap.getFormattedStatus();
			
			String blockInfo = "§7搜索: " + blockFinder.getFormattedStatus();
			
			String boatInfo = "§7自动船: " + boatNav.getFormattedStatus();

			String playerInfo = "§7玩家: " + playerFinder.getFormattedStatus();

			String chunkInfo = "§7区块: " + chunkVersion.getFormattedStatus();

			String socraticInfo = "§7苏格拉底: " + SocraticManager.getInstance().getFormattedStatus();

			String botInfo = "§7Bot: " + BotManager.getInstance().formattedStatus();

			String posInfo = String.format("§7坐标: %.0f, %.0f, %.0f",
				client.player.getX(), client.player.getY(), client.player.getZ());
			
			String hint = "§8O=击退 H=传送 G=重力 J=速度 K=瞄准 L=水晶 Z=重锤 I=投掷界面 Y=立即投掷 B=右键 U=灵魂 ==隐藏框 R=选项";

			java.util.List<String> allLines = new java.util.ArrayList<>();
			allLines.addAll(java.util.List.of(kbInfo, gravInfo, speedInfo, aimInfo,
				crystalInfo, maceInfo, throwInfo, freecamInfo, optionsInfo, structInfo, seedInfo,
				elytraInfo, blockInfo, boatInfo, playerInfo, chunkInfo, socraticInfo, botInfo));
			if (playerFinder.isEnabled() && playerFinder.getPlayerCount() > 0) {
				allLines.addAll(playerFinder.getDetailLines());
			}
			allLines.add(posInfo);
			allLines.add(hint);

			int maxWidth = 0;
			for (String line : allLines) {
				int w = client.font.width(line.replaceAll("§.", ""));
				if (w > maxWidth) maxWidth = w;
			}
			
			int totalLines = allLines.size();
			drawContext.fill(x - 2, y - 2, x + maxWidth + 4, y + lineHeight * totalLines + 2, 0x80000000);
			
			int lineIdx = 0;
			for (String line : allLines) {
				boolean shadow = lineIdx < totalLines - 1;
				drawContext.drawString(client.font, line, x, y + lineHeight * lineIdx,
					shadow ? 0xFFFFFFFF : 0xFF666666, shadow);
				lineIdx++;
			}
		});
	}
}
