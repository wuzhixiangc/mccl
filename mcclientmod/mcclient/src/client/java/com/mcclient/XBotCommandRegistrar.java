package com.mcclient;

import com.mojang.brigadier.arguments.DoubleArgumentType;
import com.mojang.brigadier.arguments.IntegerArgumentType;
import com.mojang.brigadier.arguments.StringArgumentType;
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

public final class XBotCommandRegistrar {
    private XBotCommandRegistrar() {
    }

    public static void register() {
        ClientCommandRegistrationCallback.EVENT.register((dispatcher, registryAccess) -> dispatcher.register(ClientCommandManager.literal("xbot")
            .executes(ctx -> feedback(help()))
            .then(ClientCommandManager.literal("help").executes(ctx -> feedback(help())))
            .then(ClientCommandManager.literal("launch")
                .then(ClientCommandManager.argument("name", StringArgumentType.word())
                    .executes(ctx -> feedback(XBotManager.getInstance().launch(StringArgumentType.getString(ctx, "name"))))))
            .then(ClientCommandManager.literal("logout")
                .then(ClientCommandManager.argument("name", StringArgumentType.word())
                    .executes(ctx -> feedback(XBotManager.getInstance().logout(StringArgumentType.getString(ctx, "name"))))))
            .then(ClientCommandManager.literal("list").executes(ctx -> feedback(XBotManager.getInstance().listStatus())))
            .then(ClientCommandManager.literal("status")
                .then(ClientCommandManager.argument("name", StringArgumentType.word())
                    .executes(ctx -> feedback(XBotManager.getInstance().status(StringArgumentType.getString(ctx, "name"))))))
            .then(ClientCommandManager.literal("chat")
                .then(ClientCommandManager.argument("name", StringArgumentType.word())
                    .then(ClientCommandManager.argument("message", StringArgumentType.greedyString())
                        .executes(ctx -> feedback(XBotManager.getInstance().chat(StringArgumentType.getString(ctx, "name"), StringArgumentType.getString(ctx, "message")))))))
            .then(ClientCommandManager.literal("command")
                .then(ClientCommandManager.argument("name", StringArgumentType.word())
                    .then(ClientCommandManager.argument("command", StringArgumentType.greedyString())
                        .executes(ctx -> feedback(XBotManager.getInstance().command(StringArgumentType.getString(ctx, "name"), StringArgumentType.getString(ctx, "command")))))))
            .then(ClientCommandManager.literal("goto")
                .then(ClientCommandManager.argument("name", StringArgumentType.word())
                    .then(ClientCommandManager.literal("aim").executes(ctx -> {
                        CommandAimTarget aim = CommandAimTarget.resolve();
                        return feedback(XBotManager.getInstance().position(StringArgumentType.getString(ctx, "name"), "goto", aim.x(), aim.y(), aim.z()));
                    }))
                    .then(positionArgs("goto"))))
            .then(ClientCommandManager.literal("fly")
                .then(ClientCommandManager.argument("name", StringArgumentType.word())
                    .then(ClientCommandManager.literal("aim").executes(ctx -> {
                        CommandAimTarget aim = CommandAimTarget.resolve();
                        return feedback(XBotManager.getInstance().position(StringArgumentType.getString(ctx, "name"), "fly", aim.x(), aim.y(), aim.z()));
                    }))
                    .then(positionArgs("fly"))))
            .then(ClientCommandManager.literal("lookat")
                .then(ClientCommandManager.argument("name", StringArgumentType.word())
                    .then(ClientCommandManager.literal("aim").executes(ctx -> {
                        CommandAimTarget aim = CommandAimTarget.resolve();
                        return feedback(XBotManager.getInstance().position(StringArgumentType.getString(ctx, "name"), "lookat", aim.x(), aim.y(), aim.z()));
                    }))
                    .then(positionArgs("lookat"))))
            .then(ClientCommandManager.literal("allowfly")
                .then(ClientCommandManager.argument("name", StringArgumentType.word())
                    .then(ClientCommandManager.literal("on").executes(ctx -> feedback(XBotManager.getInstance().setBoolean(StringArgumentType.getString(ctx, "name"), "allowfly", true))))
                    .then(ClientCommandManager.literal("off").executes(ctx -> feedback(XBotManager.getInstance().setBoolean(StringArgumentType.getString(ctx, "name"), "allowfly", false))))))
            .then(ClientCommandManager.literal("stop")
                .then(ClientCommandManager.argument("name", StringArgumentType.word())
                    .executes(ctx -> feedback(XBotManager.getInstance().action(StringArgumentType.getString(ctx, "name"), "stop")))))
            .then(ClientCommandManager.literal("unfollow")
                .then(ClientCommandManager.argument("name", StringArgumentType.word())
                    .executes(ctx -> feedback(XBotManager.getInstance().action(StringArgumentType.getString(ctx, "name"), "unfollow")))))
            .then(ClientCommandManager.literal("follow_entity")
                .then(ClientCommandManager.argument("name", StringArgumentType.word())
                    .then(ClientCommandManager.literal("aim").executes(ctx -> {
                        CommandAimTarget aim = CommandAimTarget.resolve();
                        if (aim.entityId() < 0) return feedback("§c准星没有瞄准实体");
                        return feedback(XBotManager.getInstance().integer(StringArgumentType.getString(ctx, "name"), "follow_entity", "entityId", aim.entityId()));
                    }))
                    .then(ClientCommandManager.argument("entityId", IntegerArgumentType.integer(0))
                        .executes(ctx -> feedback(XBotManager.getInstance().integer(
                            StringArgumentType.getString(ctx, "name"), "follow_entity", "entityId", IntegerArgumentType.getInteger(ctx, "entityId")))))))
            .then(ClientCommandManager.literal("follow")
                .then(ClientCommandManager.argument("name", StringArgumentType.word())
                    .executes(ctx -> feedback(XBotManager.getInstance().action(StringArgumentType.getString(ctx, "name"), "follow")))
                    .then(ClientCommandManager.argument("player", StringArgumentType.word())
                        .executes(ctx -> feedback(XBotManager.getInstance().text(
                            StringArgumentType.getString(ctx, "name"), "follow", "player", StringArgumentType.getString(ctx, "player")))))))
            .then(ClientCommandManager.literal("use")
                .then(ClientCommandManager.argument("name", StringArgumentType.word())
                    .executes(ctx -> feedback(XBotManager.getInstance().action(StringArgumentType.getString(ctx, "name"), "use")))))
            .then(ClientCommandManager.literal("attack")
                .then(ClientCommandManager.argument("name", StringArgumentType.word())
                    .executes(ctx -> feedback(XBotManager.getInstance().action(StringArgumentType.getString(ctx, "name"), "attack")))
                    .then(ClientCommandManager.argument("range", DoubleArgumentType.doubleArg(1.0, 64.0))
                        .executes(ctx -> feedback(XBotManager.getInstance().position(
                            StringArgumentType.getString(ctx, "name"), "attack",
                            DoubleArgumentType.getDouble(ctx, "range"), 0, 0))))))
            .then(ClientCommandManager.literal("attackid")
                .then(ClientCommandManager.argument("name", StringArgumentType.word())
                    .then(ClientCommandManager.literal("aim").executes(ctx -> {
                        CommandAimTarget aim = CommandAimTarget.resolve();
                        if (aim.entityId() < 0) return feedback("§c准星没有瞄准实体");
                        return feedback(XBotManager.getInstance().integer(StringArgumentType.getString(ctx, "name"), "attackid", "entityId", aim.entityId()));
                    }))
                    .then(ClientCommandManager.argument("entityId", IntegerArgumentType.integer(0))
                        .executes(ctx -> feedback(XBotManager.getInstance().integer(
                            StringArgumentType.getString(ctx, "name"), "attackid", "entityId", IntegerArgumentType.getInteger(ctx, "entityId")))))))
            .then(ClientCommandManager.literal("interact")
                .then(ClientCommandManager.argument("name", StringArgumentType.word())
                    .then(ClientCommandManager.literal("aim").executes(ctx -> {
                        CommandAimTarget aim = CommandAimTarget.resolve();
                        if (aim.entityId() < 0) return feedback("§c准星没有瞄准实体");
                        return feedback(XBotManager.getInstance().integer(StringArgumentType.getString(ctx, "name"), "interact", "entityId", aim.entityId()));
                    }))
                    .then(ClientCommandManager.argument("entityId", IntegerArgumentType.integer(0))
                        .executes(ctx -> feedback(XBotManager.getInstance().integer(
                            StringArgumentType.getString(ctx, "name"), "interact", "entityId", IntegerArgumentType.getInteger(ctx, "entityId")))))))
            .then(ClientCommandManager.literal("useblock")
                .then(ClientCommandManager.argument("name", StringArgumentType.word())
                    .then(ClientCommandManager.literal("aim").executes(ctx -> {
                        CommandAimTarget aim = CommandAimTarget.resolve();
                        return feedback(XBotManager.getInstance().block(StringArgumentType.getString(ctx, "name"), "useblock", aim.blockX(), aim.blockY(), aim.blockZ(), aim.face()));
                    }))
                    .then(blockArgs("useblock"))))
            .then(ClientCommandManager.literal("specialblock")
                .then(ClientCommandManager.argument("name", StringArgumentType.word())
                    .then(ClientCommandManager.literal("aim").executes(ctx -> {
                        CommandAimTarget aim = CommandAimTarget.resolve();
                        return feedback(XBotManager.getInstance().block(StringArgumentType.getString(ctx, "name"), "specialblock", aim.blockX(), aim.blockY(), aim.blockZ(), aim.face()));
                    }))
                    .then(blockArgs("specialblock"))))
            .then(ClientCommandManager.literal("dig")
                .then(ClientCommandManager.argument("name", StringArgumentType.word())
                    .then(ClientCommandManager.literal("start").then(blockArgs("dig_start")))
                    .then(ClientCommandManager.literal("stop").then(blockArgs("dig_stop")))
                    .then(ClientCommandManager.literal("abort").then(blockArgs("dig_abort")))))
            .then(ClientCommandManager.literal("slot")
                .then(ClientCommandManager.argument("name", StringArgumentType.word())
                    .then(ClientCommandManager.argument("slot", IntegerArgumentType.integer(0, 8))
                        .executes(ctx -> feedback(XBotManager.getInstance().slot(StringArgumentType.getString(ctx, "name"), IntegerArgumentType.getInteger(ctx, "slot")))))))
            .then(ClientCommandManager.literal("drop")
                .then(ClientCommandManager.argument("name", StringArgumentType.word())
                    .executes(ctx -> feedback(XBotManager.getInstance().drop(StringArgumentType.getString(ctx, "name"), true)))))
            .then(ClientCommandManager.literal("dropone")
                .then(ClientCommandManager.argument("name", StringArgumentType.word())
                    .executes(ctx -> feedback(XBotManager.getInstance().drop(StringArgumentType.getString(ctx, "name"), false)))))
            .then(ClientCommandManager.literal("respawn")
                .then(ClientCommandManager.argument("name", StringArgumentType.word())
                    .executes(ctx -> feedback(XBotManager.getInstance().action(StringArgumentType.getString(ctx, "name"), "respawn")))))
            .then(ClientCommandManager.literal("debug")
                .then(ClientCommandManager.argument("name", StringArgumentType.word())
                    .then(ClientCommandManager.literal("on").executes(ctx -> feedback(XBotManager.getInstance().setBoolean(StringArgumentType.getString(ctx, "name"), "debug", true))))
                    .then(ClientCommandManager.literal("off").executes(ctx -> feedback(XBotManager.getInstance().setBoolean(StringArgumentType.getString(ctx, "name"), "debug", false))))))
            .then(ClientCommandManager.literal("releaseuse")
                .then(ClientCommandManager.argument("name", StringArgumentType.word())
                    .executes(ctx -> feedback(XBotManager.getInstance().action(StringArgumentType.getString(ctx, "name"), "releaseuse")))))
            .then(ClientCommandManager.literal("offhand")
                .then(ClientCommandManager.argument("name", StringArgumentType.word())
                    .executes(ctx -> feedback(XBotManager.getInstance().action(StringArgumentType.getString(ctx, "name"), "offhand")))))
            .then(ClientCommandManager.literal("closecontainer")
                .then(ClientCommandManager.argument("name", StringArgumentType.word())
                    .executes(ctx -> feedback(XBotManager.getInstance().action(StringArgumentType.getString(ctx, "name"), "closecontainer")))))
            .then(ClientCommandManager.literal("close_container")
                .then(ClientCommandManager.argument("name", StringArgumentType.word())
                    .executes(ctx -> feedback(XBotManager.getInstance().action(StringArgumentType.getString(ctx, "name"), "closecontainer")))))
            .then(ClientCommandManager.literal("getitem_from_container")
                .then(ClientCommandManager.argument("name", StringArgumentType.word())
                    .then(ClientCommandManager.argument("slot", IntegerArgumentType.integer(0, 127))
                        .executes(ctx -> feedback(XBotManager.getInstance().integer(
                            StringArgumentType.getString(ctx, "name"), "getitem_from_container", "slot", IntegerArgumentType.getInteger(ctx, "slot")))))))
            .then(ClientCommandManager.literal("getitem_from_containter")
                .then(ClientCommandManager.argument("name", StringArgumentType.word())
                    .then(ClientCommandManager.argument("slot", IntegerArgumentType.integer(0, 127))
                        .executes(ctx -> feedback(XBotManager.getInstance().integer(
                            StringArgumentType.getString(ctx, "name"), "getitem_from_container", "slot", IntegerArgumentType.getInteger(ctx, "slot")))))))
            .then(ClientCommandManager.literal("collect")
                .then(ClientCommandManager.argument("name", StringArgumentType.word())
                    .executes(ctx -> feedback(XBotManager.getInstance().action(StringArgumentType.getString(ctx, "name"), "collect")))
                    .then(ClientCommandManager.argument("radius", DoubleArgumentType.doubleArg(1.0, 64.0))
                        .executes(ctx -> feedback(XBotManager.getInstance().position(
                            StringArgumentType.getString(ctx, "name"), "collect",
                            DoubleArgumentType.getDouble(ctx, "radius"), 0, 0))))))
            .then(ClientCommandManager.literal("transfer")
                .then(ClientCommandManager.argument("name", StringArgumentType.word())
                    .executes(ctx -> feedback(XBotManager.getInstance().action(StringArgumentType.getString(ctx, "name"), "transfer")))))
            .then(ClientCommandManager.literal("antiafk")
                .then(ClientCommandManager.argument("name", StringArgumentType.word())
                    .then(ClientCommandManager.literal("on").executes(ctx -> feedback(XBotManager.getInstance().setBoolean(StringArgumentType.getString(ctx, "name"), "antiafk", true))))
                    .then(ClientCommandManager.literal("off").executes(ctx -> feedback(XBotManager.getInstance().setBoolean(StringArgumentType.getString(ctx, "name"), "antiafk", false))))))
        ));
    }

    private static com.mojang.brigadier.builder.RequiredArgumentBuilder<FabricClientCommandSource, Double> positionArgs(String action) {
        return ClientCommandManager.argument("x", DoubleArgumentType.doubleArg())
            .then(ClientCommandManager.argument("y", DoubleArgumentType.doubleArg())
                .then(ClientCommandManager.argument("z", DoubleArgumentType.doubleArg())
                    .executes(ctx -> feedback(XBotManager.getInstance().position(
                        StringArgumentType.getString(ctx, "name"),
                        action,
                        DoubleArgumentType.getDouble(ctx, "x"),
                        DoubleArgumentType.getDouble(ctx, "y"),
                        DoubleArgumentType.getDouble(ctx, "z"))))));
    }

    private static com.mojang.brigadier.builder.RequiredArgumentBuilder<FabricClientCommandSource, Integer> blockArgs(String action) {
        return ClientCommandManager.argument("x", IntegerArgumentType.integer())
            .then(ClientCommandManager.argument("y", IntegerArgumentType.integer())
                .then(ClientCommandManager.argument("z", IntegerArgumentType.integer())
                    .executes(ctx -> feedback(XBotManager.getInstance().block(
                        StringArgumentType.getString(ctx, "name"), action,
                        IntegerArgumentType.getInteger(ctx, "x"),
                        IntegerArgumentType.getInteger(ctx, "y"),
                        IntegerArgumentType.getInteger(ctx, "z"), 1)))
                    .then(ClientCommandManager.argument("face", IntegerArgumentType.integer(0, 5))
                        .executes(ctx -> feedback(XBotManager.getInstance().block(
                            StringArgumentType.getString(ctx, "name"), action,
                            IntegerArgumentType.getInteger(ctx, "x"),
                            IntegerArgumentType.getInteger(ctx, "y"),
                            IntegerArgumentType.getInteger(ctx, "z"),
                            IntegerArgumentType.getInteger(ctx, "face")))))));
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
            §6/xbot 帮助
            §f/xbot launch <name> §7启动真实 Fabric 客户端 xbot
            §f/xbot logout/list/status <name> §7生命周期和状态
            §f/xbot chat/command/goto/follow/lookat/use/useblock/specialblock/dig §7控制客户端
            §f/xbot allowfly/fly/slot/drop/dropone/respawn/stop §7常用控制
            §7坐标命令支持 aim，由主客户端准星解析。
            """;
    }

}
