package com.mcclient;

import com.mcclient.gui.BotInventoryScreen;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.network.chat.Component;

import java.util.ArrayList;
import java.util.Collection;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;

public class BotManager {
    private static final int MAX_NOTIFICATIONS_PER_BOT_TICK = 4;

    private static BotManager instance;

    private final Map<String, BotProfile> bots = new LinkedHashMap<>();
    private Screen pendingScreen;

    private BotManager() {
    }

    public static BotManager getInstance() {
        if (instance == null) {
            instance = new BotManager();
        }
        return instance;
    }

    public void tick() {
        if (pendingScreen != null) {
            Minecraft.getInstance().setScreen(pendingScreen);
            pendingScreen = null;
        }
        for (BotProfile bot : bots.values()) {
            bot.tick();
            for (int shown = 0; shown < MAX_NOTIFICATIONS_PER_BOT_TICK; shown++) {
                String notification = bot.consumeNotification();
                if (notification == null) break;
                if (notification.isBlank()) continue;
                sendFeedback("§7[Bot:" + bot.name() + "] §f" + notification);
            }
        }
    }

    public BotProfile create(String name) {
        String key = normalize(name);
        BotProfile existing = bots.get(key);
        if (existing != null) return existing;
        BotProfile profile = new BotProfile(name);
        bots.put(key, profile);
        return profile;
    }

    public boolean delete(String name) {
        BotProfile profile = bots.remove(normalize(name));
        if (profile == null) return false;
        if (profile.connection() != null) {
            profile.connection().logout("已删除");
        }
        return true;
    }

    public BotProfile get(String name) {
        return bots.get(normalize(name));
    }

    public BotProfile getOrCreate(String name) {
        BotProfile profile = get(name);
        return profile == null ? create(name) : profile;
    }

    public Collection<BotProfile> all() {
        return bots.values();
    }

    public List<BotProfile> resolveAll(String names) {
        List<BotProfile> result = new ArrayList<>();
        for (String part : names.split("\\s+")) {
            if (part.isBlank()) continue;
            BotProfile profile = get(part);
            if (profile != null) result.add(profile);
        }
        return result;
    }

    public String login(String name) {
        BotProfile profile = getOrCreate(name);
        BotConnection connection = profile.connection();
        if (connection == null) {
            connection = new BotConnection(profile);
            profile.setConnection(connection);
        }
        connection.login();
        return "§a正在登录 bot: §e" + profile.name();
    }

    public String logout(String name) {
        BotProfile profile = get(name);
        if (profile == null) return missing(name);
        if (profile.connection() != null) {
            profile.connection().logout("已登出");
        } else {
            profile.setState(BotProfile.State.OFFLINE);
            profile.setLastMessage("已登出");
        }
        return "§e已登出 bot: §f" + profile.name();
    }

    public int logoutAll() {
        int count = 0;
        for (BotProfile profile : bots.values()) {
            if (profile.connection() != null || profile.state() == BotProfile.State.ONLINE) {
                logout(profile.name());
                count++;
            }
        }
        return count;
    }

    public String setGoto(String name, double x, double y, double z) {
        BotProfile profile = requireOnline(name);
        if (profile == null) return missingOrOffline(name);
        profile.connection().goTo(x, y, z);
        return String.format(Locale.ROOT, "§a%s 前往 %.1f %.1f %.1f", profile.name(), x, y, z);
    }

    public String follow(String name, String target) {
        BotProfile profile = requireOnline(name);
        if (profile == null) return missingOrOffline(name);
        profile.setTask(BotTask.follow(target == null || target.isBlank() ? "主玩家" : target));
        return "§a" + profile.name() + " 开始跟随 " + profile.task().targetName();
    }

    public String followEntity(String name, int entityId) {
        BotProfile profile = requireOnline(name);
        if (profile == null) return missingOrOffline(name);
        profile.setTask(BotTask.followEntity(entityId));
        return "§a" + profile.name() + " 开始跟随实体 " + entityId;
    }

    public String unfollow(String name) {
        BotProfile profile = requireOnline(name);
        if (profile == null) return missingOrOffline(name);
        profile.connection().stopFollow();
        return "§e" + profile.name() + " 已停止跟随";
    }

    public String debug(String name, boolean enabled) {
        BotProfile profile = requireOnline(name);
        if (profile == null) return missingOrOffline(name);
        profile.connection().setDebug(enabled);
        return "§a" + profile.name() + (enabled
            ? " 开启调试信息 §7(跟随中每秒输出一次，目标过远/等待同步也会提示)"
            : " 关闭调试信息");
    }

    public String showLogs(String name, boolean enabled) {
        BotProfile profile = get(name);
        if (profile == null) return missing(name);
        profile.setShowLogs(enabled);
        return "§a" + profile.name() + (enabled ? " 开启聊天/反馈日志显示" : " 关闭聊天/反馈日志显示");
    }

    public String allowFly(String name, boolean enabled) {
        BotProfile profile = requireOnline(name);
        if (profile == null) return missingOrOffline(name);
        profile.connection().allowFly(enabled);
        return "§a" + profile.name() + (enabled ? " 允许飞行" : " 关闭飞行，恢复物理");
    }

    public String setPhysics(String name, boolean enabled) {
        BotProfile profile = requireOnline(name);
        if (profile == null) return missingOrOffline(name);
        profile.connection().setPhysics(enabled);
        return "§a" + profile.name() + (enabled ? " 开启物理引擎" : " 关闭物理引擎");
    }

    public String setSpeed(String name, double speed) {
        BotProfile profile = requireOnline(name);
        if (profile == null) return missingOrOffline(name);
        profile.connection().setSpeed(speed);
        return String.format(Locale.ROOT, "§a%s 移动速度设置为 %.2f", profile.name(), speed);
    }

    public String fly(String name, double x, double y, double z) {
        BotProfile profile = requireOnline(name);
        if (profile == null) return missingOrOffline(name);
        profile.connection().flyTo(x, y, z);
        return String.format(Locale.ROOT, "§a%s fly 前往 %.1f %.1f %.1f", profile.name(), x, y, z);
    }

    public String stop(String name) {
        BotProfile profile = get(name);
        if (profile == null) return missing(name);
        if (profile.connection() != null) {
            profile.connection().stopFollow();
        }
        profile.setTask(BotTask.idle());
        profile.setLastMessage("任务停止");
        return "§e已停止 " + profile.name();
    }

    public String chat(String name, String message) {
        BotProfile profile = requireOnline(name);
        if (profile == null) return missingOrOffline(name);
        profile.connection().chat(message);
        return "§a聊天已发送给 " + profile.name();
    }

    public String command(String name, String command) {
        BotProfile profile = requireOnline(name);
        if (profile == null) return missingOrOffline(name);
        String normalized = command.startsWith("/") ? command : "/" + command;
        profile.connection().chat(normalized);
        return "§a命令已发送给 " + profile.name() + ": §f" + normalized;
    }

    public String attack(String name) {
        return attack(name, 5.0);
    }

    public String attack(String name, double range) {
        BotProfile profile = requireOnline(name);
        if (profile == null) return missingOrOffline(name);
        profile.connection().attack(range);
        return String.format(Locale.ROOT, "§a%s 瞄准并攻击 %.1f 格内实体", profile.name(), range);
    }

    public String attackEntity(String name, int entityId) {
        BotProfile profile = requireOnline(name);
        if (profile == null) return missingOrOffline(name);
        profile.connection().attackEntity(entityId);
        return "§a" + profile.name() + " 瞄准并攻击实体 " + entityId;
    }

    public String interactEntity(String name, int entityId) {
        BotProfile profile = requireOnline(name);
        if (profile == null) return missingOrOffline(name);
        profile.connection().interactEntity(entityId);
        return "§a" + profile.name() + " 瞄准并右键实体 " + entityId;
    }

    public String lookAt(String name, double x, double y, double z) {
        BotProfile profile = requireOnline(name);
        if (profile == null) return missingOrOffline(name);
        profile.connection().lookAt(x, y, z);
        return String.format(Locale.ROOT, "§a%s 看向 %.1f %.1f %.1f", profile.name(), x, y, z);
    }

    public String use(String name) {
        BotProfile profile = requireOnline(name);
        if (profile == null) return missingOrOffline(name);
        profile.connection().use();
        return "§a" + profile.name() + " 右键";
    }

    public String useBlock(String name, int x, int y, int z, int face) {
        BotProfile profile = requireOnline(name);
        if (profile == null) return missingOrOffline(name);
        profile.connection().useBlock(x, y, z, face);
        return String.format(Locale.ROOT, "§a%s 右键方块 %d %d %d", profile.name(), x, y, z);
    }

    public String specialBlock(String name, int x, int y, int z, int face) {
        BotProfile profile = requireOnline(name);
        if (profile == null) return missingOrOffline(name);
        profile.connection().specialBlock(x, y, z, face);
        return String.format(Locale.ROOT, "§a%s 使用特殊方块 %d %d %d", profile.name(), x, y, z);
    }

    public String getItemFromContainer(String name, int slot) {
        BotProfile profile = requireOnline(name);
        if (profile == null) return missingOrOffline(name);
        profile.connection().getItemFromContainer(slot);
        return "§a" + profile.name() + " 从当前容器槽位 " + slot + " 取物";
    }

    public String clickContainer(String name, int slot, int button, int mode) {
        BotProfile profile = requireOnline(name);
        if (profile == null) return missingOrOffline(name);
        profile.connection().clickContainer(slot, button, mode);
        return String.format(Locale.ROOT, "§a%s 点击当前容器槽位 %d button=%d mode=%d", profile.name(), slot, button, mode);
    }

    public String closeContainer(String name) {
        BotProfile profile = requireOnline(name);
        if (profile == null) return missingOrOffline(name);
        profile.connection().closeContainer();
        return "§a" + profile.name() + " 关闭当前容器";
    }

    public String respawn(String name) {
        BotProfile profile = requireOnline(name);
        if (profile == null) return missingOrOffline(name);
        profile.connection().respawn();
        return "§a" + profile.name() + " 复活请求已发送";
    }

    public String slot(String name, int slot) {
        BotProfile profile = requireOnline(name);
        if (profile == null) return missingOrOffline(name);
        profile.connection().selectSlot(slot);
        return "§a" + profile.name() + " 切换到槽位 " + slot;
    }

    public String requestInventory(String name) {
        BotProfile profile = requireOnline(name);
        if (profile == null) return missingOrOffline(name);
        profile.connection().requestInventory();
        return "§a" + profile.name() + " 已请求背包刷新";
    }

    public String openInventoryUi(String name) {
        BotProfile profile = requireOnline(name);
        if (profile == null) return missingOrOffline(name);
        profile.connection().requestInventory();
        openScreenNextTick(new BotInventoryScreen(Minecraft.getInstance().screen, profile));
        return "§a打开 " + profile.name() + " 背包UI";
    }

    public String runFunction(String name, String functionSpec, String args) {
        BotProfile profile = requireOnline(name);
        if (profile == null) return missingOrOffline(name);
        profile.connection().runFunction(functionSpec, args == null ? "" : args);
        return "§a" + profile.name() + " 正在运行 Python 函数: §f" + functionSpec;
    }

    public String stopFunction(String name, boolean force) {
        BotProfile profile = requireOnline(name);
        if (profile == null) return missingOrOffline(name);
        profile.connection().stopFunction(force);
        return "§e" + profile.name() + (force ? " 已请求强制停止 Python 函数" : " 已请求停止 Python 函数");
    }

    public String cpvp(String name, String ignoreList) {
        return cpvp(name, ignoreList, false);
    }

    public String cpvp(String name, String ignoreList, boolean aggressive) {
        BotProfile profile = requireOnline(name);
        if (profile == null) return missingOrOffline(name);
        String normalizedIgnore = ignoreList == null ? "" : ignoreList.trim();
        List<String> ignoreParts = new ArrayList<>();
        for (String part : normalizedIgnore.split("\\s+")) {
            if (part.isBlank()) continue;
            if (part.equalsIgnoreCase("aggressive") || part.equalsIgnoreCase("aggro") || part.equals("激进")) {
                aggressive = true;
                continue;
            }
            ignoreParts.add(part);
        }
        normalizedIgnore = String.join(" ", ignoreParts);
        profile.connection().startCpvp(normalizedIgnore, aggressive);
        return "§a" + profile.name() + " 开始水晶/重生锚PvP"
            + (aggressive ? " §c激进" : "")
            + (normalizedIgnore.isBlank() ? "" : "，忽略: §f" + normalizedIgnore);
    }

    public String cpvpStop(String name) {
        BotProfile profile = requireOnline(name);
        if (profile == null) return missingOrOffline(name);
        profile.connection().stopCpvp();
        return "§e" + profile.name() + " 已停止CPVP";
    }

    public String pve(String name, String ignoreList) {
        BotProfile profile = requireOnline(name);
        if (profile == null) return missingOrOffline(name);
        String normalizedIgnore = ignoreList == null ? "" : ignoreList.trim();
        profile.connection().startPve(normalizedIgnore);
        return "§a" + profile.name() + " 开始PVE" + (normalizedIgnore.isBlank() ? "" : "，忽略: §f" + normalizedIgnore);
    }

    public String pveStop(String name) {
        BotProfile profile = requireOnline(name);
        if (profile == null) return missingOrOffline(name);
        profile.connection().stopPve();
        return "§e" + profile.name() + " 已停止PVE";
    }

    public String drop(String name) {
        BotProfile profile = requireOnline(name);
        if (profile == null) return missingOrOffline(name);
        profile.connection().dropAll();
        return "§a" + profile.name() + " 丢出物品请求";
    }

    public String dropOne(String name) {
        BotProfile profile = requireOnline(name);
        if (profile == null) return missingOrOffline(name);
        profile.connection().dropOne();
        return "§a" + profile.name() + " 丢出一个物品请求";
    }

    public String dig(String name, String action, int x, int y, int z, int face) {
        BotProfile profile = requireOnline(name);
        if (profile == null) return missingOrOffline(name);
        profile.connection().dig(action, x, y, z, face);
        return String.format(Locale.ROOT, "§a%s 挖掘%s %d %d %d", profile.name(), action, x, y, z);
    }

    public String releaseUse(String name) {
        BotProfile profile = requireOnline(name);
        if (profile == null) return missingOrOffline(name);
        profile.connection().releaseUse();
        return "§a" + profile.name() + " 松开右键/蓄力";
    }

    public String offhand(String name) {
        BotProfile profile = requireOnline(name);
        if (profile == null) return missingOrOffline(name);
        profile.connection().swapOffhand();
        return "§a" + profile.name() + " 切换副手";
    }

    public String collect(String name, double radius) {
        BotProfile profile = requireOnline(name);
        if (profile == null) return missingOrOffline(name);
        profile.setTask(BotTask.collect(radius));
        return String.format(Locale.ROOT, "§a%s 开始拾取 %.1f 格内物品", profile.name(), radius);
    }

    public String antiAfk(String name, boolean enabled) {
        BotProfile profile = requireOnline(name);
        if (profile == null) return missingOrOffline(name);
        profile.setTask(enabled ? BotTask.antiAfk() : BotTask.idle());
        return "§a" + profile.name() + (enabled ? " 开启防AFK" : " 关闭防AFK");
    }

    public String transfer(String name) {
        BotProfile profile = requireOnline(name);
        if (profile == null) return missingOrOffline(name);
        profile.setTask(BotTask.transfer());
        return "§a" + profile.name() + " 准备给主玩家丢物品";
    }

    public String status(String name) {
        BotProfile profile = get(name);
        return profile == null ? missing(name) : profile.detail();
    }

    public String detailedInfo(String name) {
        BotProfile profile = get(name);
        if (profile == null) return missing(name);
        int inventoryItems = countPresent(profile.inventorySlots());
        int hotbarItems = countPresent(profile.hotbarSlots());
        int containerItems = countPresent(profile.containerSlots());
        return String.format(Locale.ROOT,
            "§e%s\n§7状态: §f%s §7任务: §f%s\n§7坐标: §f%.2f %.2f %.2f §7视角: §f%.1f %.1f\n§7血量: §f%.1f §7快捷栏: §f%d §7日志: §f%s\n§7窗口: §f%d type=%d state=%d §7物品: §fhotbar=%d inventory=%d container=%d\n§8%s",
            profile.name(),
            profile.state().displayName(),
            profile.task().describe(),
            profile.x(), profile.y(), profile.z(),
            profile.yaw(), profile.pitch(),
            profile.health(),
            profile.selectedSlot(),
            profile.showLogs() ? "on" : "off",
            profile.inventoryWindowId(),
            profile.inventoryWindowType(),
            profile.inventoryStateId(),
            hotbarItems,
            inventoryItems,
            containerItems,
            profile.lastMessage());
    }

    public String inventoryText(String name) {
        BotProfile profile = get(name);
        if (profile == null) return missing(name);
        return "§e" + profile.name() + " 背包快照"
            + formatSlotSection("hotbar", profile.hotbarSlots())
            + formatSlotSection("inventory", profile.inventorySlots())
            + formatSlotSection("container", profile.containerSlots());
    }

    public String windowInfo(String name) {
        BotProfile profile = get(name);
        if (profile == null) return missing(name);
        return String.format(Locale.ROOT,
            "§e%s §7window=%d type=%d state=%d open=%s containerSlots=%d nonEmpty=%d rawBytes=%d rawUpdates=%d",
            profile.name(),
            profile.inventoryWindowId(),
            profile.inventoryWindowType(),
            profile.inventoryStateId(),
            profile.hasOpenContainer(),
            profile.containerSlots().size(),
            countPresent(profile.containerSlots()),
            profile.rawWindowItemsHex().length() / 2,
            profile.rawSlotUpdates().size());
    }

    public String pythonApiHelp() {
        return """
            §6Bot Python API
            §7函数目录: §f%s/config/mcclient/functions
            §f/bot function <name> <file[:func]> [args] §7运行 main(api,*args)
            §7OOP: §fapi.pos api.rot api.movement api.inventory api.window api.world api.entities api.item api.chat
            §7Query: §fapi.entities.query/nearest/named/by_type api.world.query/nearest/find/passable/solid api.query_entities api.query_blocks
            §7状态: §fstate position rotation health selected_slot selected_item hotbar_slot offhand_item inventory hotbar main_inventory container current_window entities nearest_entity query_entities find_entities nearest_matching_entity aim movement block block_name find_blocks nearby_blocks query_blocks nearest_block is_chunk_loaded
            §7移动: §flook_at move_to follow_to goto stop clear_task allow_fly fly_to set_speed speed
            §7动作: §fchat command slot use use_once throw_item start_use use_for hold_use charge_item use_block use_held_item_on_block debug show_logs collect anti_afk transfer
            §7交互: §fattack_nearest attack_entity interact_entity dig_start dig_stop dig_abort drop drop_one release_use offhand respawn swing click_container get_item_from_container quick_move move_slot swap_with_hotbar drop_window_slot close_container request_inventory
            §7工具: §fsleep log is_running
            """.formatted(System.getProperty("user.dir"));
    }

    public String listStatus() {
        if (bots.isEmpty()) return "§7还没有 bot，先输入 §f/bot create <名字>";
        StringBuilder builder = new StringBuilder("§7Bot列表:");
        for (BotProfile profile : bots.values()) {
            builder.append("\n").append(profile.summary());
        }
        return builder.toString();
    }

    public String formattedStatus() {
        if (bots.isEmpty()) return "无";
        long online = bots.values().stream().filter(BotProfile::isOnline).count();
        return String.format("%d个 在线%d", bots.size(), online);
    }

    public String attachOfflineClient(String name) {
        BotProfile profile = get(name);
        if (profile == null) return missing(name);
        BotConnection connection = profile.connection();
        if (connection == null) {
            connection = new BotConnection(profile);
            profile.setConnection(connection);
        }
        return connection.attachProxyClient();
    }

    public void openScreenNextTick(Screen screen) {
        this.pendingScreen = screen;
    }

    public void sendFeedback(String message) {
        Minecraft client = Minecraft.getInstance();
        if (client.player != null) {
            client.player.displayClientMessage(Component.literal(message), false);
        }
    }

    private BotProfile requireOnline(String name) {
        BotProfile profile = get(name);
        if (profile == null || !profile.isOnline() || profile.connection() == null) return null;
        return profile;
    }

    private String missingOrOffline(String name) {
        BotProfile profile = get(name);
        if (profile == null) return missing(name);
        return "§c" + profile.name() + " 还没在线，先输入 §f/bot login " + profile.name();
    }

    private String missing(String name) {
        return "§c没有这个 bot: §f" + name + " §7先输入 /bot create " + name;
    }

    private String normalize(String name) {
        return name.toLowerCase(Locale.ROOT);
    }

    private static int countPresent(List<BotInventorySlot> slots) {
        int count = 0;
        for (BotInventorySlot slot : slots) {
            if (slot.present()) count++;
        }
        return count;
    }

    private static String formatSlotSection(String title, List<BotInventorySlot> slots) {
        StringBuilder builder = new StringBuilder("\n§7").append(title).append(":");
        int shown = 0;
        for (BotInventorySlot slot : slots) {
            if (!slot.present()) continue;
            builder.append("\n§8  [").append(slot.slot()).append("] §f").append(slot.displayName());
            shown++;
            if (shown >= 36) {
                builder.append("\n§8  ...");
                break;
            }
        }
        if (shown == 0) {
            builder.append(" §8(empty)");
        }
        return builder.toString();
    }
}
