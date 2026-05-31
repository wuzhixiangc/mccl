package com.mcclient.gui;

import com.mcclient.BotManager;
import com.mcclient.BotProfile;
import net.minecraft.client.gui.GuiGraphics;
import net.minecraft.client.gui.components.Button;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.network.chat.Component;

import java.util.ArrayList;
import java.util.List;

public class BotAttachMultiScreen extends Screen {
    private final Screen parent;
    private final List<BotProfile> bots;

    public BotAttachMultiScreen(Screen parent, List<BotProfile> bots) {
        super(Component.literal("多Bot控制"));
        this.parent = parent;
        this.bots = new ArrayList<>(bots);
    }

    @Override
    protected void init() {
        super.init();
        int cx = this.width / 2;
        int y = 38;
        int rowH = 24;
        int nameW = 80;
        int btnW = 48;

        for (BotProfile bot : bots) {
            int rowY = y;
            addButton(cx - 150, rowY, nameW, 20, bot.name(), () -> this.minecraft.setScreen(new BotAttachScreen(this, bot)));
            addButton(cx - 66, rowY, btnW, 20, "登录", () -> BotManager.getInstance().login(bot.name()));
            addButton(cx - 14, rowY, btnW, 20, "跟随", () -> BotManager.getInstance().follow(bot.name(), "主玩家"));
            addButton(cx + 38, rowY, btnW, 20, "攻击", () -> BotManager.getInstance().attack(bot.name()));
            addButton(cx + 90, rowY, btnW, 20, "停止", () -> BotManager.getInstance().stop(bot.name()));
            y += rowH;
            if (y > this.height - 70) break;
        }

        addButton(cx - 150, this.height - 52, 70, 20, "全部登录", () -> bots.forEach(bot -> BotManager.getInstance().login(bot.name())));
        addButton(cx - 75, this.height - 52, 70, 20, "全部跟随", () -> bots.forEach(bot -> BotManager.getInstance().follow(bot.name(), "主玩家")));
        addButton(cx, this.height - 52, 70, 20, "全部停止", () -> bots.forEach(bot -> BotManager.getInstance().stop(bot.name())));
        addButton(cx + 75, this.height - 52, 70, 20, "全部登出", () -> bots.forEach(bot -> BotManager.getInstance().logout(bot.name())));
        addButton(cx - 60, this.height - 28, 120, 20, "完成", this::onClose);
    }

    private void addButton(int x, int y, int w, int h, String label, Runnable action) {
        this.addRenderableWidget(Button.builder(Component.literal(label), button -> action.run()).bounds(x, y, w, h).build());
    }

    @Override
    public void render(GuiGraphics guiGraphics, int mouseX, int mouseY, float partialTick) {
        super.render(guiGraphics, mouseX, mouseY, partialTick);
        guiGraphics.drawCenteredString(this.font, this.title, this.width / 2, 14, 0xFFFFFF);
        int y = 26;
        for (BotProfile bot : bots) {
            guiGraphics.drawString(this.font, bot.state().displayName() + " " + bot.task().describe(),
                this.width / 2 + 145, y + 15, 0xFFAAAAAA, false);
            y += 24;
            if (y > this.height - 70) break;
        }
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
