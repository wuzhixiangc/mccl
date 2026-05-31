package com.mcclient.gui;

import com.mcclient.BotManager;
import com.mcclient.BotProfile;
import net.minecraft.client.gui.GuiGraphics;
import net.minecraft.client.gui.components.Button;
import net.minecraft.client.gui.components.EditBox;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.network.chat.Component;

public class BotAttachScreen extends Screen {
    private final Screen parent;
    private final BotProfile bot;
    private EditBox chatBox;
    private EditBox gotoBox;

    public BotAttachScreen(Screen parent, BotProfile bot) {
        super(Component.literal("Bot控制: " + bot.name()));
        this.parent = parent;
        this.bot = bot;
    }

    @Override
    protected void init() {
        super.init();
        int cx = this.width / 2;
        int y = 42;
        int w = 92;
        int h = 20;

        addButton(cx - 146, y, w, h, "登录", () -> BotManager.getInstance().login(bot.name()));
        addButton(cx - 48, y, w, h, "登出", () -> BotManager.getInstance().logout(bot.name()));
        addButton(cx + 50, y, w, h, "停止", () -> BotManager.getInstance().stop(bot.name()));
        y += 25;

        addButton(cx - 48, y, w, h, "前进", () -> move(1.0, 0.0, false, false));
        y += 25;
        addButton(cx - 146, y, w, h, "左移", () -> move(0.0, -1.0, false, false));
        addButton(cx - 48, y, w, h, "后退", () -> move(-1.0, 0.0, false, false));
        addButton(cx + 50, y, w, h, "右移", () -> move(0.0, 1.0, false, false));
        y += 25;

        addButton(cx - 146, y, w, h, "左转", () -> look(-15.0f, 0.0f));
        addButton(cx - 48, y, w, h, "跳", () -> move(0.0, 0.0, true, false));
        addButton(cx + 50, y, w, h, "右转", () -> look(15.0f, 0.0f));
        y += 25;

        addButton(cx - 146, y, w, h, "抬头", () -> look(0.0f, -10.0f));
        addButton(cx - 48, y, w, h, "攻击", this::attack);
        addButton(cx + 50, y, w, h, "低头", () -> look(0.0f, 10.0f));
        y += 25;

        addButton(cx - 146, y, w, h, "右键", this::use);
        addButton(cx - 48, y, w, h, "跟随我", () -> BotManager.getInstance().follow(bot.name(), "主玩家"));
        addButton(cx + 50, y, w, h, "丢物品", () -> BotManager.getInstance().drop(bot.name()));
        y += 25;

        int slotW = 30;
        for (int i = 0; i < 9; i++) {
            int slot = i;
            addButton(cx - 150 + i * (slotW + 3), y, slotW, h, String.valueOf(i), () -> BotManager.getInstance().slot(bot.name(), slot));
        }
        y += 25;

        addButton(cx - 146, y, w, h, "拾取", () -> BotManager.getInstance().collect(bot.name(), 8.0));
        addButton(cx - 48, y, w, h, "转移", () -> BotManager.getInstance().transfer(bot.name()));
        addButton(cx + 50, y, w, h, "防AFK", () -> BotManager.getInstance().antiAfk(bot.name(), true));
        y += 26;

        chatBox = new EditBox(this.font, cx - 150, y, 300, 20, Component.literal("聊天/命令"));
        chatBox.setHint(Component.literal("输入聊天或 /server command"));
        this.addRenderableWidget(chatBox);
        y += 24;
        addButton(cx - 150, y, 145, h, "发送聊天", () -> {
            if (!chatBox.getValue().isBlank()) {
                BotManager.getInstance().chat(bot.name(), chatBox.getValue());
                chatBox.setValue("");
            }
        });
        addButton(cx + 5, y, 145, h, "关闭防AFK", () -> BotManager.getInstance().antiAfk(bot.name(), false));
        y += 26;

        gotoBox = new EditBox(this.font, cx - 150, y, 300, 20, Component.literal("x y z"));
        gotoBox.setHint(Component.literal("输入坐标，例如 0 80 0"));
        this.addRenderableWidget(gotoBox);
        y += 24;
        addButton(cx - 150, y, 145, h, "去坐标", this::goToFromBox);
        addButton(cx + 5, y, 145, h, "完成", this::onClose);
    }

    private void addButton(int x, int y, int w, int h, String label, Runnable action) {
        this.addRenderableWidget(Button.builder(Component.literal(label), button -> action.run()).bounds(x, y, w, h).build());
    }

    private void move(double forward, double strafe, boolean jump, boolean sneak) {
        if (bot.connection() != null) {
            bot.connection().move(forward, strafe, jump, sneak);
        }
    }

    private void look(float yaw, float pitch) {
        if (bot.connection() != null) {
            bot.connection().look(yaw, pitch);
        }
    }

    private void attack() {
        BotManager.getInstance().attack(bot.name());
    }

    private void use() {
        BotManager.getInstance().use(bot.name());
    }

    private void goToFromBox() {
        String[] parts = gotoBox.getValue().trim().split("\\s+");
        if (parts.length != 3) {
            BotManager.getInstance().sendFeedback("§c坐标格式: x y z，例如 0 80 0");
            return;
        }
        try {
            BotManager.getInstance().setGoto(bot.name(),
                Double.parseDouble(parts[0]),
                Double.parseDouble(parts[1]),
                Double.parseDouble(parts[2]));
        } catch (NumberFormatException ex) {
            BotManager.getInstance().sendFeedback("§c坐标必须是数字");
        }
    }

    @Override
    public void render(GuiGraphics guiGraphics, int mouseX, int mouseY, float partialTick) {
        super.render(guiGraphics, mouseX, mouseY, partialTick);
        guiGraphics.drawCenteredString(this.font, this.title, this.width / 2, 16, 0xFFFFFF);
        guiGraphics.drawCenteredString(this.font, bot.detail(), this.width / 2, 29, 0xFFFFFF);
    }

    @Override
    public void onClose() {
        if (this.minecraft != null) {
            this.minecraft.setScreen(parent);
        }
    }

    @Override
    public boolean isPauseScreen() {
        return false;
    }
}
