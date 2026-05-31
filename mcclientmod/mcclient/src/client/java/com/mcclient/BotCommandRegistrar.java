package com.mcclient;

import com.mcclient.gui.BotAttachMultiScreen;
import com.mcclient.gui.BotAttachScreen;
import com.mojang.brigadier.arguments.DoubleArgumentType;
import com.mojang.brigadier.arguments.IntegerArgumentType;
import com.mojang.brigadier.arguments.StringArgumentType;
import com.mojang.brigadier.builder.RequiredArgumentBuilder;
import net.fabricmc.fabric.api.client.command.v2.ClientCommandManager;
import net.fabricmc.fabric.api.client.command.v2.ClientCommandRegistrationCallback;
import net.fabricmc.fabric.api.client.command.v2.FabricClientCommandSource;
import net.minecraft.client.Minecraft;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.network.chat.Component;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.EntityHitResult;
import net.minecraft.world.phys.HitResult;
import net.minecraft.world.phys.Vec3;

import java.util.List;

public final class BotCommandRegistrar {
    private BotCommandRegistrar() {
    }

    public static void register() {
        ClientCommandRegistrationCallback.EVENT.register((dispatcher, registryAccess) -> {
            dispatcher.register(ClientCommandManager.literal("bot")
                .executes(ctx -> feedback(help()))
                .then(ClientCommandManager.literal("help")
                    .executes(ctx -> feedback(help())))
                .then(ClientCommandManager.literal("create")
                    .then(ClientCommandManager.argument("name", StringArgumentType.word())
                        .executes(ctx -> {
                            String name = StringArgumentType.getString(ctx, "name");
                            BotProfile profile = BotManager.getInstance().create(name);
                            return feedback("§a已创建 bot: §e" + profile.name() + " §7下一步: /bot login " + profile.name());
                        })))
                .then(ClientCommandManager.literal("delete")
                    .then(ClientCommandManager.argument("name", StringArgumentType.word())
                        .executes(ctx -> {
                            String name = StringArgumentType.getString(ctx, "name");
                            boolean removed = BotManager.getInstance().delete(name);
                            return feedback(removed ? "§e已删除 bot: §f" + name : "§c没有这个 bot: §f" + name);
                        })))
                .then(ClientCommandManager.literal("login")
                    .then(ClientCommandManager.argument("name", StringArgumentType.word())
                        .executes(ctx -> feedback(BotManager.getInstance().login(StringArgumentType.getString(ctx, "name"))))))
                .then(ClientCommandManager.literal("logout")
                    .then(ClientCommandManager.argument("name", StringArgumentType.word())
                        .executes(ctx -> feedback(BotManager.getInstance().logout(StringArgumentType.getString(ctx, "name"))))))
                .then(ClientCommandManager.literal("logoutall")
                    .executes(ctx -> {
                        int count = BotManager.getInstance().logoutAll();
                        return feedback("§e已登出 " + count + " 个 bot");
                    }))
                .then(ClientCommandManager.literal("list")
                    .executes(ctx -> feedback(BotManager.getInstance().listStatus())))
                .then(ClientCommandManager.literal("status")
                    .then(ClientCommandManager.argument("name", StringArgumentType.word())
                        .executes(ctx -> feedback(BotManager.getInstance().status(StringArgumentType.getString(ctx, "name"))))))
                .then(ClientCommandManager.literal("info")
                    .then(ClientCommandManager.argument("name", StringArgumentType.word())
                        .executes(ctx -> feedback(BotManager.getInstance().detailedInfo(StringArgumentType.getString(ctx, "name"))))))
                .then(ClientCommandManager.literal("inventory")
                    .then(ClientCommandManager.argument("name", StringArgumentType.word())
                        .executes(ctx -> feedback(BotManager.getInstance().inventoryText(StringArgumentType.getString(ctx, "name"))))))
                .then(ClientCommandManager.literal("window")
                    .then(ClientCommandManager.argument("name", StringArgumentType.word())
                        .executes(ctx -> feedback(BotManager.getInstance().windowInfo(StringArgumentType.getString(ctx, "name"))))))
                .then(ClientCommandManager.literal("api")
                    .executes(ctx -> feedback(BotManager.getInstance().pythonApiHelp())))
                .then(ClientCommandManager.literal("inventory_ui")
                    .then(ClientCommandManager.argument("name", StringArgumentType.word())
                        .executes(ctx -> feedback(BotManager.getInstance().openInventoryUi(StringArgumentType.getString(ctx, "name"))))))
                .then(ClientCommandManager.literal("function")
                    .then(ClientCommandManager.argument("name", StringArgumentType.word())
                        .then(ClientCommandManager.argument("function", StringArgumentType.string())
                            .executes(ctx -> feedback(BotManager.getInstance().runFunction(
                                StringArgumentType.getString(ctx, "name"),
                                StringArgumentType.getString(ctx, "function"),
                                "")))
                            .then(ClientCommandManager.argument("args", StringArgumentType.greedyString())
                                .executes(ctx -> feedback(BotManager.getInstance().runFunction(
                                    StringArgumentType.getString(ctx, "name"),
                                    StringArgumentType.getString(ctx, "function"),
                                    StringArgumentType.getString(ctx, "args"))))))))
                .then(ClientCommandManager.literal("function_stop")
                    .then(ClientCommandManager.argument("name", StringArgumentType.word())
                        .executes(ctx -> feedback(BotManager.getInstance().stopFunction(
                            StringArgumentType.getString(ctx, "name"), false)))))
                .then(ClientCommandManager.literal("function_force_stop")
                    .then(ClientCommandManager.argument("name", StringArgumentType.word())
                        .executes(ctx -> feedback(BotManager.getInstance().stopFunction(
                            StringArgumentType.getString(ctx, "name"), true)))))
                .then(ClientCommandManager.literal("cpvp")
                    .then(ClientCommandManager.argument("name", StringArgumentType.word())
                        .executes(ctx -> feedback(BotManager.getInstance().cpvp(
                            StringArgumentType.getString(ctx, "name"), "")))
                        .then(ClientCommandManager.literal("aggressive")
                            .executes(ctx -> feedback(BotManager.getInstance().cpvp(
                                StringArgumentType.getString(ctx, "name"), "", true)))
                            .then(ClientCommandManager.literal("ignore")
                                .then(ClientCommandManager.argument("ignore", StringArgumentType.greedyString())
                                    .executes(ctx -> feedback(BotManager.getInstance().cpvp(
                                        StringArgumentType.getString(ctx, "name"),
                                        StringArgumentType.getString(ctx, "ignore"),
                                        true)))))
                            .then(ClientCommandManager.argument("ignore", StringArgumentType.greedyString())
                                .executes(ctx -> feedback(BotManager.getInstance().cpvp(
                                    StringArgumentType.getString(ctx, "name"),
                                    StringArgumentType.getString(ctx, "ignore"),
                                    true)))))
                        .then(ClientCommandManager.literal("ignore")
                            .then(ClientCommandManager.argument("ignore", StringArgumentType.greedyString())
                                .executes(ctx -> feedback(BotManager.getInstance().cpvp(
                                    StringArgumentType.getString(ctx, "name"),
                                    StringArgumentType.getString(ctx, "ignore"))))))
                        .then(ClientCommandManager.argument("ignore", StringArgumentType.greedyString())
                            .executes(ctx -> feedback(BotManager.getInstance().cpvp(
                                StringArgumentType.getString(ctx, "name"),
                                StringArgumentType.getString(ctx, "ignore")))))))
                .then(ClientCommandManager.literal("cpvp_stop")
                    .then(ClientCommandManager.argument("name", StringArgumentType.word())
                        .executes(ctx -> feedback(BotManager.getInstance().cpvpStop(
                            StringArgumentType.getString(ctx, "name"))))))
                .then(ClientCommandManager.literal("pve")
                    .then(ClientCommandManager.argument("name", StringArgumentType.word())
                        .executes(ctx -> feedback(BotManager.getInstance().pve(
                            StringArgumentType.getString(ctx, "name"), "")))
                        .then(ClientCommandManager.argument("ignore", StringArgumentType.greedyString())
                            .executes(ctx -> feedback(BotManager.getInstance().pve(
                                StringArgumentType.getString(ctx, "name"),
                                StringArgumentType.getString(ctx, "ignore")))))))
                .then(ClientCommandManager.literal("pve_stop")
                    .then(ClientCommandManager.argument("name", StringArgumentType.word())
                        .executes(ctx -> feedback(BotManager.getInstance().pveStop(
                            StringArgumentType.getString(ctx, "name"))))))
                .then(ClientCommandManager.literal("chat")
                    .then(ClientCommandManager.argument("name", StringArgumentType.word())
                        .then(ClientCommandManager.argument("message", StringArgumentType.greedyString())
                            .executes(ctx -> feedback(BotManager.getInstance().chat(
                                StringArgumentType.getString(ctx, "name"),
                                StringArgumentType.getString(ctx, "message")))))))
                .then(ClientCommandManager.literal("command")
                    .then(ClientCommandManager.argument("name", StringArgumentType.word())
                        .then(ClientCommandManager.argument("command", StringArgumentType.greedyString())
                            .executes(ctx -> feedback(BotManager.getInstance().command(
                                StringArgumentType.getString(ctx, "name"),
                                StringArgumentType.getString(ctx, "command")))))))
                .then(ClientCommandManager.literal("goto")
                    .then(ClientCommandManager.argument("name", StringArgumentType.word())
                        .then(ClientCommandManager.literal("aim")
                            .executes(ctx -> {
                                CommandAimTarget aim = CommandAimTarget.resolve();
                                return feedback(BotManager.getInstance().setGoto(
                                    StringArgumentType.getString(ctx, "name"),
                                    aim.x(), aim.y(), aim.z()));
                            }))
                        .then(ClientCommandManager.argument("x", DoubleArgumentType.doubleArg())
                            .then(ClientCommandManager.argument("y", DoubleArgumentType.doubleArg())
                                .then(ClientCommandManager.argument("z", DoubleArgumentType.doubleArg())
                                    .executes(ctx -> feedback(BotManager.getInstance().setGoto(
                                        StringArgumentType.getString(ctx, "name"),
                                        DoubleArgumentType.getDouble(ctx, "x"),
                                        DoubleArgumentType.getDouble(ctx, "y"),
                                        DoubleArgumentType.getDouble(ctx, "z")))))))))
                .then(ClientCommandManager.literal("follow")
                    .then(ClientCommandManager.argument("name", StringArgumentType.word())
                        .executes(ctx -> feedback(BotManager.getInstance().follow(StringArgumentType.getString(ctx, "name"), "主玩家")))
                        .then(ClientCommandManager.argument("player", StringArgumentType.word())
                            .executes(ctx -> feedback(BotManager.getInstance().follow(
                                StringArgumentType.getString(ctx, "name"),
                                StringArgumentType.getString(ctx, "player")))))))
                .then(ClientCommandManager.literal("unfollow")
                    .then(ClientCommandManager.argument("name", StringArgumentType.word())
                        .executes(ctx -> feedback(BotManager.getInstance().unfollow(StringArgumentType.getString(ctx, "name"))))))
                .then(ClientCommandManager.literal("follow_entity")
                    .then(ClientCommandManager.argument("name", StringArgumentType.word())
                        .then(ClientCommandManager.literal("aim")
                            .executes(ctx -> {
                                CommandAimTarget aim = CommandAimTarget.resolve();
                                if (aim.entityId() < 0) return feedback("§c准星没有瞄准实体");
                                return feedback(BotManager.getInstance().followEntity(
                                    StringArgumentType.getString(ctx, "name"), aim.entityId()));
                            }))
                        .then(ClientCommandManager.argument("entityId", IntegerArgumentType.integer(0))
                            .executes(ctx -> feedback(BotManager.getInstance().followEntity(
                                StringArgumentType.getString(ctx, "name"),
                                IntegerArgumentType.getInteger(ctx, "entityId")))))))
                .then(ClientCommandManager.literal("debug")
                    .then(ClientCommandManager.argument("name", StringArgumentType.word())
                        .then(ClientCommandManager.literal("on")
                            .executes(ctx -> feedback(BotManager.getInstance().debug(StringArgumentType.getString(ctx, "name"), true))))
                        .then(ClientCommandManager.literal("off")
                            .executes(ctx -> feedback(BotManager.getInstance().debug(StringArgumentType.getString(ctx, "name"), false))))))
                .then(ClientCommandManager.literal("show_logs")
                    .then(ClientCommandManager.argument("name", StringArgumentType.word())
                        .then(ClientCommandManager.literal("on")
                            .executes(ctx -> feedback(BotManager.getInstance().showLogs(StringArgumentType.getString(ctx, "name"), true))))
                        .then(ClientCommandManager.literal("off")
                            .executes(ctx -> feedback(BotManager.getInstance().showLogs(StringArgumentType.getString(ctx, "name"), false))))))
                .then(ClientCommandManager.literal("allowfly")
                    .then(ClientCommandManager.argument("name", StringArgumentType.word())
                        .then(ClientCommandManager.literal("on")
                            .executes(ctx -> feedback(BotManager.getInstance().allowFly(StringArgumentType.getString(ctx, "name"), true))))
                        .then(ClientCommandManager.literal("off")
                            .executes(ctx -> feedback(BotManager.getInstance().allowFly(StringArgumentType.getString(ctx, "name"), false))))))
                .then(ClientCommandManager.literal("physics")
                    .then(ClientCommandManager.argument("name", StringArgumentType.word())
                        .then(ClientCommandManager.literal("on")
                            .executes(ctx -> feedback(BotManager.getInstance().setPhysics(StringArgumentType.getString(ctx, "name"), true))))
                        .then(ClientCommandManager.literal("off")
                            .executes(ctx -> feedback(BotManager.getInstance().setPhysics(StringArgumentType.getString(ctx, "name"), false))))))
                .then(ClientCommandManager.literal("set_speed")
                    .then(ClientCommandManager.argument("name", StringArgumentType.word())
                        .then(ClientCommandManager.argument("speed", DoubleArgumentType.doubleArg(0.03, 0.34))
                            .executes(ctx -> feedback(BotManager.getInstance().setSpeed(
                                StringArgumentType.getString(ctx, "name"),
                                DoubleArgumentType.getDouble(ctx, "speed")))))))
                .then(ClientCommandManager.literal("fly")
                    .then(ClientCommandManager.argument("name", StringArgumentType.word())
                        .then(ClientCommandManager.literal("aim")
                            .executes(ctx -> {
                                CommandAimTarget aim = CommandAimTarget.resolve();
                                return feedback(BotManager.getInstance().fly(
                                    StringArgumentType.getString(ctx, "name"),
                                    aim.x(), aim.y(), aim.z()));
                            }))
                        .then(ClientCommandManager.argument("x", DoubleArgumentType.doubleArg())
                            .then(ClientCommandManager.argument("y", DoubleArgumentType.doubleArg())
                                .then(ClientCommandManager.argument("z", DoubleArgumentType.doubleArg())
                                    .executes(ctx -> feedback(BotManager.getInstance().fly(
                                        StringArgumentType.getString(ctx, "name"),
                                        DoubleArgumentType.getDouble(ctx, "x"),
                                        DoubleArgumentType.getDouble(ctx, "y"),
                                        DoubleArgumentType.getDouble(ctx, "z")))))))))
                .then(ClientCommandManager.literal("stop")
                    .then(ClientCommandManager.argument("name", StringArgumentType.word())
                        .executes(ctx -> feedback(BotManager.getInstance().stop(StringArgumentType.getString(ctx, "name"))))))
                .then(ClientCommandManager.literal("attack")
                    .then(ClientCommandManager.argument("name", StringArgumentType.word())
                        .executes(ctx -> feedback(BotManager.getInstance().attack(StringArgumentType.getString(ctx, "name"))))
                        .then(ClientCommandManager.argument("range", DoubleArgumentType.doubleArg(1.0, 64.0))
                            .executes(ctx -> feedback(BotManager.getInstance().attack(
                                StringArgumentType.getString(ctx, "name"),
                                DoubleArgumentType.getDouble(ctx, "range")))))))
                .then(ClientCommandManager.literal("attackid")
                    .then(ClientCommandManager.argument("name", StringArgumentType.word())
                        .then(ClientCommandManager.literal("aim")
                            .executes(ctx -> {
                                CommandAimTarget aim = CommandAimTarget.resolve();
                                if (aim.entityId() < 0) return feedback("§c准星没有瞄准实体");
                                return feedback(BotManager.getInstance().attackEntity(
                                    StringArgumentType.getString(ctx, "name"), aim.entityId()));
                            }))
                        .then(ClientCommandManager.argument("entityId", IntegerArgumentType.integer(0))
                            .executes(ctx -> feedback(BotManager.getInstance().attackEntity(
                                StringArgumentType.getString(ctx, "name"),
                                IntegerArgumentType.getInteger(ctx, "entityId")))))))
                .then(ClientCommandManager.literal("interact")
                    .then(ClientCommandManager.argument("name", StringArgumentType.word())
                        .then(ClientCommandManager.literal("aim")
                            .executes(ctx -> {
                                CommandAimTarget aim = CommandAimTarget.resolve();
                                if (aim.entityId() < 0) return feedback("§c准星没有瞄准实体");
                                return feedback(BotManager.getInstance().interactEntity(
                                    StringArgumentType.getString(ctx, "name"), aim.entityId()));
                            }))
                        .then(ClientCommandManager.argument("entityId", IntegerArgumentType.integer(0))
                            .executes(ctx -> feedback(BotManager.getInstance().interactEntity(
                                StringArgumentType.getString(ctx, "name"),
                                IntegerArgumentType.getInteger(ctx, "entityId")))))))
                .then(ClientCommandManager.literal("lookat")
                    .then(ClientCommandManager.argument("name", StringArgumentType.word())
                        .then(ClientCommandManager.literal("aim")
                            .executes(ctx -> {
                                CommandAimTarget aim = CommandAimTarget.resolve();
                                return feedback(BotManager.getInstance().lookAt(
                                    StringArgumentType.getString(ctx, "name"),
                                    aim.x(), aim.y(), aim.z()));
                            }))
                        .then(ClientCommandManager.argument("x", DoubleArgumentType.doubleArg())
                            .then(ClientCommandManager.argument("y", DoubleArgumentType.doubleArg())
                                .then(ClientCommandManager.argument("z", DoubleArgumentType.doubleArg())
                                    .executes(ctx -> feedback(BotManager.getInstance().lookAt(
                                        StringArgumentType.getString(ctx, "name"),
                                        DoubleArgumentType.getDouble(ctx, "x"),
                                        DoubleArgumentType.getDouble(ctx, "y"),
                                        DoubleArgumentType.getDouble(ctx, "z")))))))))
                .then(ClientCommandManager.literal("use")
                    .then(ClientCommandManager.argument("name", StringArgumentType.word())
                        .executes(ctx -> feedback(BotManager.getInstance().use(StringArgumentType.getString(ctx, "name"))))))
                .then(ClientCommandManager.literal("useblock")
                    .then(ClientCommandManager.argument("name", StringArgumentType.word())
                        .then(ClientCommandManager.literal("aim")
                            .executes(ctx -> {
                                CommandAimTarget aim = CommandAimTarget.resolve();
                                return feedback(BotManager.getInstance().useBlock(
                                    StringArgumentType.getString(ctx, "name"),
                                    aim.blockX(), aim.blockY(), aim.blockZ(), aim.face()));
                            })
                            .then(ClientCommandManager.argument("face", IntegerArgumentType.integer(0, 5))
                                .executes(ctx -> {
                                    CommandAimTarget aim = CommandAimTarget.resolve();
                                    return feedback(BotManager.getInstance().useBlock(
                                        StringArgumentType.getString(ctx, "name"),
                                        aim.blockX(), aim.blockY(), aim.blockZ(),
                                        IntegerArgumentType.getInteger(ctx, "face")));
                                })))
                        .then(ClientCommandManager.argument("x", IntegerArgumentType.integer())
                            .then(ClientCommandManager.argument("y", IntegerArgumentType.integer())
                                .then(ClientCommandManager.argument("z", IntegerArgumentType.integer())
                                    .executes(ctx -> feedback(BotManager.getInstance().useBlock(
                                        StringArgumentType.getString(ctx, "name"),
                                        IntegerArgumentType.getInteger(ctx, "x"),
                                        IntegerArgumentType.getInteger(ctx, "y"),
                                        IntegerArgumentType.getInteger(ctx, "z"),
                                        1)))
                                    .then(ClientCommandManager.argument("face", IntegerArgumentType.integer(0, 5))
                                        .executes(ctx -> feedback(BotManager.getInstance().useBlock(
                                            StringArgumentType.getString(ctx, "name"),
                                            IntegerArgumentType.getInteger(ctx, "x"),
                                            IntegerArgumentType.getInteger(ctx, "y"),
                                            IntegerArgumentType.getInteger(ctx, "z"),
                                            IntegerArgumentType.getInteger(ctx, "face"))))))))))
                .then(ClientCommandManager.literal("specialblock")
                    .then(ClientCommandManager.argument("name", StringArgumentType.word())
                        .then(ClientCommandManager.literal("aim")
                            .executes(ctx -> {
                                CommandAimTarget aim = CommandAimTarget.resolve();
                                return feedback(BotManager.getInstance().specialBlock(
                                    StringArgumentType.getString(ctx, "name"),
                                    aim.blockX(), aim.blockY(), aim.blockZ(), aim.face()));
                            })
                            .then(ClientCommandManager.argument("face", IntegerArgumentType.integer(0, 5))
                                .executes(ctx -> {
                                    CommandAimTarget aim = CommandAimTarget.resolve();
                                    return feedback(BotManager.getInstance().specialBlock(
                                        StringArgumentType.getString(ctx, "name"),
                                        aim.blockX(), aim.blockY(), aim.blockZ(),
                                        IntegerArgumentType.getInteger(ctx, "face")));
                                })))
                        .then(ClientCommandManager.argument("x", IntegerArgumentType.integer())
                            .then(ClientCommandManager.argument("y", IntegerArgumentType.integer())
                                .then(ClientCommandManager.argument("z", IntegerArgumentType.integer())
                                    .executes(ctx -> feedback(BotManager.getInstance().specialBlock(
                                        StringArgumentType.getString(ctx, "name"),
                                        IntegerArgumentType.getInteger(ctx, "x"),
                                        IntegerArgumentType.getInteger(ctx, "y"),
                                        IntegerArgumentType.getInteger(ctx, "z"),
                                        1)))
                                    .then(ClientCommandManager.argument("face", IntegerArgumentType.integer(0, 5))
                                        .executes(ctx -> feedback(BotManager.getInstance().specialBlock(
                                            StringArgumentType.getString(ctx, "name"),
                                            IntegerArgumentType.getInteger(ctx, "x"),
                                            IntegerArgumentType.getInteger(ctx, "y"),
                                            IntegerArgumentType.getInteger(ctx, "z"),
                                            IntegerArgumentType.getInteger(ctx, "face"))))))))))
                .then(containerGetCommand("getitem_from_container"))
                .then(containerGetCommand("getitem_from_containter"))
                .then(containerClickCommand("clickcontainer"))
                .then(containerClickCommand("click_container"))
                .then(ClientCommandManager.literal("closecontainer")
                    .then(ClientCommandManager.argument("name", StringArgumentType.word())
                        .executes(ctx -> feedback(BotManager.getInstance().closeContainer(StringArgumentType.getString(ctx, "name"))))))
                .then(ClientCommandManager.literal("close_container")
                    .then(ClientCommandManager.argument("name", StringArgumentType.word())
                        .executes(ctx -> feedback(BotManager.getInstance().closeContainer(StringArgumentType.getString(ctx, "name"))))))
                .then(ClientCommandManager.literal("respawn")
                    .then(ClientCommandManager.argument("name", StringArgumentType.word())
                        .executes(ctx -> feedback(BotManager.getInstance().respawn(StringArgumentType.getString(ctx, "name"))))))
                .then(ClientCommandManager.literal("slot")
                    .then(ClientCommandManager.argument("name", StringArgumentType.word())
                        .then(ClientCommandManager.argument("slot", IntegerArgumentType.integer(0, 8))
                            .executes(ctx -> feedback(BotManager.getInstance().slot(
                                StringArgumentType.getString(ctx, "name"),
                                IntegerArgumentType.getInteger(ctx, "slot")))))))
                .then(ClientCommandManager.literal("drop")
                    .then(ClientCommandManager.argument("name", StringArgumentType.word())
                        .executes(ctx -> feedback(BotManager.getInstance().drop(StringArgumentType.getString(ctx, "name"))))))
                .then(ClientCommandManager.literal("dropone")
                    .then(ClientCommandManager.argument("name", StringArgumentType.word())
                        .executes(ctx -> feedback(BotManager.getInstance().dropOne(StringArgumentType.getString(ctx, "name"))))))
                .then(ClientCommandManager.literal("releaseuse")
                    .then(ClientCommandManager.argument("name", StringArgumentType.word())
                        .executes(ctx -> feedback(BotManager.getInstance().releaseUse(StringArgumentType.getString(ctx, "name"))))))
                .then(ClientCommandManager.literal("offhand")
                    .then(ClientCommandManager.argument("name", StringArgumentType.word())
                        .executes(ctx -> feedback(BotManager.getInstance().offhand(StringArgumentType.getString(ctx, "name"))))))
                .then(ClientCommandManager.literal("dig")
                    .then(ClientCommandManager.argument("name", StringArgumentType.word())
                        .then(ClientCommandManager.literal("start")
                            .then(digAim("start"))
                            .then(digPosition("start")))
                        .then(ClientCommandManager.literal("stop")
                            .then(digAim("stop"))
                            .then(digPosition("stop")))
                        .then(ClientCommandManager.literal("abort")
                            .then(digAim("abort"))
                            .then(digPosition("abort")))))
                .then(ClientCommandManager.literal("collect")
                    .then(ClientCommandManager.argument("name", StringArgumentType.word())
                        .executes(ctx -> feedback(BotManager.getInstance().collect(StringArgumentType.getString(ctx, "name"), 8.0)))
                        .then(ClientCommandManager.argument("radius", DoubleArgumentType.doubleArg(1.0, 64.0))
                            .executes(ctx -> feedback(BotManager.getInstance().collect(
                                StringArgumentType.getString(ctx, "name"),
                                DoubleArgumentType.getDouble(ctx, "radius")))))))
                .then(ClientCommandManager.literal("transfer")
                    .then(ClientCommandManager.argument("name", StringArgumentType.word())
                        .executes(ctx -> feedback(BotManager.getInstance().transfer(StringArgumentType.getString(ctx, "name"))))))
                .then(ClientCommandManager.literal("antiafk")
                    .then(ClientCommandManager.argument("name", StringArgumentType.word())
                        .then(ClientCommandManager.literal("on")
                            .executes(ctx -> feedback(BotManager.getInstance().antiAfk(StringArgumentType.getString(ctx, "name"), true))))
                        .then(ClientCommandManager.literal("off")
                            .executes(ctx -> feedback(BotManager.getInstance().antiAfk(StringArgumentType.getString(ctx, "name"), false))))))
                .then(ClientCommandManager.literal("attach")
                    .executes(ctx -> {
                        List<BotProfile> profiles = List.copyOf(BotManager.getInstance().all());
                        if (profiles.isEmpty()) return feedback("§c还没有 bot，先输入 /bot create <名字>");
                        BotManager.getInstance().openScreenNextTick(new BotAttachMultiScreen(null, profiles));
                        return feedback("§a正在打开全部 bot 控制界面");
                    })
                    .then(ClientCommandManager.argument("name", StringArgumentType.word())
                        .executes(ctx -> feedback(BotManager.getInstance().attachOfflineClient(StringArgumentType.getString(ctx, "name"))))))
                .then(ClientCommandManager.literal("control")
                    .then(ClientCommandManager.argument("name", StringArgumentType.word())
                        .executes(ctx -> {
                            String name = StringArgumentType.getString(ctx, "name");
                            BotProfile profile = BotManager.getInstance().get(name);
                            if (profile == null) return feedback("§c没有这个 bot: §f" + name);
                            BotManager.getInstance().openScreenNextTick(new BotAttachScreen(null, profile));
                            return feedback("§a正在打开 bot 控制界面: §e" + profile.name());
                        })))
                .then(ClientCommandManager.literal("attachmulti")
                    .then(ClientCommandManager.argument("names", StringArgumentType.greedyString())
                        .executes(ctx -> {
                            List<BotProfile> profiles = BotManager.getInstance().resolveAll(StringArgumentType.getString(ctx, "names"));
                            if (profiles.isEmpty()) return feedback("§c没有找到任何 bot，例子: /bot attachmulti a b c");
                            BotManager.getInstance().openScreenNextTick(new BotAttachMultiScreen(null, profiles));
                            return feedback("§a正在打开多 bot 控制界面: §e" + profiles.size() + " 个");
                        })))
            );
            dispatcher.register(ClientCommandManager.literal("botc")
                .then(ClientCommandManager.argument("command", StringArgumentType.greedyString())
                    .executes(ctx -> {
                        Minecraft client = Minecraft.getInstance();
                        String sender = client.player == null ? "unknown" : client.player.getName().getString();
                        String command = StringArgumentType.getString(ctx, "command");
                        CommandAimTarget aim = CommandAimTarget.resolve();
                        boolean sent = FabricBotcBridgeServer.getInstance().sendCommand(sender, command, aim);
                        if (!sent) {
                            return feedback("§cBotC bridge 未连接。先在 BotC 中执行: !connect_fabric 127.0.0.1:8765");
                        }
                        return feedback("§a已发送到 BotC: §f" + command);
                    }))
            );
        });
    }

    private static int feedback(String message) {
        Minecraft client = Minecraft.getInstance();
        if (client.player != null) {
            for (String line : message.split("\n")) {
                client.player.displayClientMessage(Component.literal(line), false);
            }
        }
        return 1;
    }

    private static String help() {
        return """
            §6/bot 帮助
            §f/bot create <name> §7创建离线名 bot
            §f/bot login <name> §7用离线名尝试进当前服务器
            §f/bot logout <name> / logoutall §7登出
            §f/bot list / status <name> §7查看状态
            §f/bot info/inventory/window <name> §7查看详细信息/背包/窗口快照
            §f/bot api §7查看Python API能力
            §f/bot attach <name> §7登出 bot 并启动同名离线客户端进当前服务器
            §f/bot control <name> §7打开单 bot 远程控制 UI
            §f/bot inventory_ui <name> §7打开bot背包/快捷栏和容器菜单UI
            §f/bot function <name> <file[:func]> [args] §7运行本地Python bot函数
            §f/bot function_stop <name> / function_force_stop <name> §7停止/强制停止函数，调用finish(api)
            §f/bot cpvp <name> [aggressive] [ignore] [忽略玩家...] / cpvp_stop <name> §7水晶/重生锚PvP玩家
            §f/bot pve <name> [忽略目标...] / pve_stop <name> §7旧版追击+攻击实体逻辑
            §f/bot attachmulti <a b c> §7打开多 bot 控制 UI
            §f/bot chat <name> <消息> §7让 bot 聊天/执行命令
            §f/bot command <name> <命令> §7让 bot 执行服务器命令
            §f/bot goto <name> <x> <y> <z>|aim §7去坐标/准星位置
            §f/bot follow <name> [player] §7跟随玩家
            §f/bot follow_entity <name> <entityId>|aim §7跟随实体
            §f/bot unfollow <name> §7停止跟随
            §f/bot debug <name> on/off §7显示follow/goto移动诊断
            §f/bot show_logs <name> on/off §7显示bot收到的聊天/服务器反馈
            §f/bot allowfly <name> on/off §7允许/关闭飞行模式
            §f/bot physics <name> on/off §7开启/手动关闭空闲物理引擎
            §f/bot set_speed <name> <speed> §7设置goto/follow/fly_to速度
            §f/bot fly <name> <x> <y> <z>|aim §7飞向坐标/准星位置
            §f/bot attack <name> [range] §7瞄准并攻击最近实体
            §f/bot attackid/interact/lookat/useblock/specialblock/dig §7实体、视角、方块控制，实体/坐标可用aim
            §f/bot specialblock <name> <x> <y> <z>|aim §7看向并使用箱子/工作台等特殊方块
            §f/bot getitem_from_container <name> <slot> §7从当前打开容器shift取出槽位物品
            §f/bot clickcontainer <name> <slot> [button] [mode] §7点击特殊菜单槽位，默认左键普通点击
            §f/bot closecontainer <name> §7关闭当前打开的容器
            §f/bot use/respawn/slot/drop/dropone/releaseuse/offhand/collect/transfer/antiafk/stop §7常用控制
            §8注意: 离线 bot 只能进允许离线名的服务器，正版服会拒绝。
            """;
    }

    private static com.mojang.brigadier.builder.LiteralArgumentBuilder<FabricClientCommandSource> containerGetCommand(String literal) {
        return ClientCommandManager.literal(literal)
            .then(ClientCommandManager.argument("name", StringArgumentType.word())
                .then(ClientCommandManager.argument("slot", IntegerArgumentType.integer(0, 127))
                    .executes(ctx -> feedback(BotManager.getInstance().getItemFromContainer(
                        StringArgumentType.getString(ctx, "name"),
                        IntegerArgumentType.getInteger(ctx, "slot"))))));
    }

    private static com.mojang.brigadier.builder.LiteralArgumentBuilder<FabricClientCommandSource> containerClickCommand(String literal) {
        return ClientCommandManager.literal(literal)
            .then(ClientCommandManager.argument("name", StringArgumentType.word())
                .then(ClientCommandManager.argument("slot", IntegerArgumentType.integer(0, 127))
                    .executes(ctx -> feedback(BotManager.getInstance().clickContainer(
                        StringArgumentType.getString(ctx, "name"),
                        IntegerArgumentType.getInteger(ctx, "slot"),
                        0,
                        0)))
                    .then(ClientCommandManager.argument("button", IntegerArgumentType.integer(0, 8))
                        .executes(ctx -> feedback(BotManager.getInstance().clickContainer(
                            StringArgumentType.getString(ctx, "name"),
                            IntegerArgumentType.getInteger(ctx, "slot"),
                            IntegerArgumentType.getInteger(ctx, "button"),
                            0)))
                        .then(ClientCommandManager.argument("mode", IntegerArgumentType.integer(0, 6))
                            .executes(ctx -> feedback(BotManager.getInstance().clickContainer(
                                StringArgumentType.getString(ctx, "name"),
                                IntegerArgumentType.getInteger(ctx, "slot"),
                                IntegerArgumentType.getInteger(ctx, "button"),
                                IntegerArgumentType.getInteger(ctx, "mode"))))))));
    }

    private static RequiredArgumentBuilder<FabricClientCommandSource, Integer> digPosition(String action) {
        return ClientCommandManager.argument("x", IntegerArgumentType.integer())
            .then(ClientCommandManager.argument("y", IntegerArgumentType.integer())
                .then(ClientCommandManager.argument("z", IntegerArgumentType.integer())
                    .executes(ctx -> feedback(BotManager.getInstance().dig(
                        StringArgumentType.getString(ctx, "name"),
                        action,
                        IntegerArgumentType.getInteger(ctx, "x"),
                        IntegerArgumentType.getInteger(ctx, "y"),
                        IntegerArgumentType.getInteger(ctx, "z"),
                        1)))
                    .then(ClientCommandManager.argument("face", IntegerArgumentType.integer(0, 5))
                        .executes(ctx -> feedback(BotManager.getInstance().dig(
                            StringArgumentType.getString(ctx, "name"),
                            action,
                            IntegerArgumentType.getInteger(ctx, "x"),
                            IntegerArgumentType.getInteger(ctx, "y"),
                            IntegerArgumentType.getInteger(ctx, "z"),
                            IntegerArgumentType.getInteger(ctx, "face")))))));
    }

    private static com.mojang.brigadier.builder.LiteralArgumentBuilder<FabricClientCommandSource> digAim(String action) {
        return ClientCommandManager.literal("aim")
            .executes(ctx -> {
                CommandAimTarget aim = CommandAimTarget.resolve();
                return feedback(BotManager.getInstance().dig(
                    StringArgumentType.getString(ctx, "name"),
                    action,
                    aim.blockX(), aim.blockY(), aim.blockZ(), aim.face()));
            })
            .then(ClientCommandManager.argument("face", IntegerArgumentType.integer(0, 5))
                .executes(ctx -> {
                    CommandAimTarget aim = CommandAimTarget.resolve();
                    return feedback(BotManager.getInstance().dig(
                        StringArgumentType.getString(ctx, "name"),
                        action,
                        aim.blockX(), aim.blockY(), aim.blockZ(),
                        IntegerArgumentType.getInteger(ctx, "face")));
                }));
    }

}
