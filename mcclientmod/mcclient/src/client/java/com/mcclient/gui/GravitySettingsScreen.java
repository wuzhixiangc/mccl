package com.mcclient.gui;

import com.mcclient.GravityManager;
import net.minecraft.client.gui.GuiGraphics;
import net.minecraft.client.gui.components.AbstractSliderButton;
import net.minecraft.client.gui.components.Button;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.network.chat.Component;

public class GravitySettingsScreen extends Screen {
    private final Screen parent;
    private final GravityManager gravityManager;

    private static final double MIN = 0.0;
    private static final double MAX = 5.0;
    private static final double RANGE = MAX - MIN;

    public GravitySettingsScreen(Screen parent) {
        super(Component.literal("重力设置"));
        this.parent = parent;
        this.gravityManager = GravityManager.getInstance();
    }

    @Override
    protected void init() {
        super.init();

        int centerX = this.width / 2;
        int startY = this.height / 2 - 50;

        AbstractSliderButton gravitySlider = new AbstractSliderButton(
            centerX - 150, startY, 300, 20,
            Component.literal("重力倍率: " + gravityManager.getFormattedGravity()),
            (gravityManager.getGravityMultiplier() - MIN) / RANGE
        ) {
            @Override
            protected void updateMessage() {
                double val = this.value * RANGE + MIN;
                gravityManager.setGravityMultiplier(val);
                this.setMessage(Component.literal("重力倍率: " + gravityManager.getFormattedGravity()));
            }

            @Override
            protected void applyValue() {
                double val = this.value * RANGE + MIN;
                gravityManager.setGravityMultiplier(val);
            }
        };
        this.addRenderableWidget(gravitySlider);

        Button toggleButton = Button.builder(
            Component.literal(gravityManager.isEnabled() ? "§a已启用" : "§c已禁用"),
            button -> {
                gravityManager.toggleEnabled();
                button.setMessage(Component.literal(gravityManager.isEnabled() ? "§a已启用" : "§c已禁用"));
            }
        ).bounds(centerX - 150, startY + 30, 300, 20).build();
        this.addRenderableWidget(toggleButton);

        this.addRenderableWidget(Button.builder(
            Component.literal("重置"),
            button -> {
                gravityManager.resetGravity();
                this.rebuildWidgets();
            }
        ).bounds(centerX - 100, startY + 65, 95, 20).build());

        this.addRenderableWidget(Button.builder(
            Component.literal("完成"),
            button -> this.onClose()
        ).bounds(centerX + 5, startY + 65, 95, 20).build());
    }

    @Override
    public void render(GuiGraphics guiGraphics, int mouseX, int mouseY, float partialTick) {
        int centerX = this.width / 2;
        int startY = this.height / 2 - 50;

        guiGraphics.drawCenteredString(this.font, this.title, centerX, 20, 0xFFFFFF);

        guiGraphics.drawCenteredString(this.font,
            "§7调整下落时的重力效果",
            centerX, startY - 25, 0xFFFFFF);

        String gravInfo = String.format("§7当前倍率: %s（仅在下落时生效）", gravityManager.getFormattedGravity());
        guiGraphics.drawString(this.font, gravInfo, centerX - 150, startY - 12, 0xAAAAAA);

        guiGraphics.drawCenteredString(this.font,
            "§e提示: 0.0x = 完全无重力, 0.1x = 几乎漂浮, 1.0x = 正常, 5.0x = 极速下落",
            centerX, startY + 95, 0xFFFFFF);

        super.render(guiGraphics, mouseX, mouseY, partialTick);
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
