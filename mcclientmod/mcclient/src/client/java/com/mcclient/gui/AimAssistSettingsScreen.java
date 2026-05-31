package com.mcclient.gui;

import com.mcclient.AimAssistManager;
import net.minecraft.client.gui.GuiGraphics;
import net.minecraft.client.gui.components.AbstractSliderButton;
import net.minecraft.client.gui.components.Button;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.network.chat.Component;

public class AimAssistSettingsScreen extends Screen {
    private final Screen parent;
    private final AimAssistManager aimManager;

    public AimAssistSettingsScreen(Screen parent) {
        super(Component.literal("瞄准辅助设置"));
        this.parent = parent;
        this.aimManager = AimAssistManager.getInstance();
    }

    @Override
    protected void init() {
        super.init();

        int centerX = this.width / 2;
        int startY = 45;
        int sliderW = 300;
        int gap = 24;

        // Enable/disable
        this.addRenderableWidget(Button.builder(
            Component.literal(aimManager.isEnabled() ? "§a瞄准辅助: 已启用" : "§c瞄准辅助: 已禁用"),
            button -> {
                aimManager.toggleEnabled();
                button.setMessage(Component.literal(aimManager.isEnabled() ? "§a瞄准辅助: 已启用" : "§c瞄准辅助: 已禁用"));
            }
        ).bounds(centerX - sliderW / 2, startY, sliderW, 20).build());

        // Range slider
        double rangeMin = AimAssistManager.getMinRange();
        double rangeMax = AimAssistManager.getMaxRange();
        this.addRenderableWidget(new AbstractSliderButton(
            centerX - sliderW / 2, startY + gap, sliderW, 20,
            Component.literal(String.format("范围: %.0f 格", aimManager.getRange())),
            (aimManager.getRange() - rangeMin) / (rangeMax - rangeMin)
        ) {
            @Override
            protected void updateMessage() {
                double val = this.value * (rangeMax - rangeMin) + rangeMin;
                aimManager.setRange(val);
                this.setMessage(Component.literal(String.format("范围: %.0f 格", aimManager.getRange())));
            }
            @Override
            protected void applyValue() {
                aimManager.setRange(this.value * (rangeMax - rangeMin) + rangeMin);
            }
        });

        // FOV slider
        double fovMin = AimAssistManager.getMinFov();
        double fovMax = AimAssistManager.getMaxFov();
        this.addRenderableWidget(new AbstractSliderButton(
            centerX - sliderW / 2, startY + gap * 2, sliderW, 20,
            Component.literal(String.format("视野角度: %.0f°", aimManager.getFov())),
            (aimManager.getFov() - fovMin) / (fovMax - fovMin)
        ) {
            @Override
            protected void updateMessage() {
                double val = this.value * (fovMax - fovMin) + fovMin;
                aimManager.setFov(val);
                this.setMessage(Component.literal(String.format("视野角度: %.0f°", aimManager.getFov())));
            }
            @Override
            protected void applyValue() {
                aimManager.setFov(this.value * (fovMax - fovMin) + fovMin);
            }
        });

        // Smoothness slider
        double sMin = AimAssistManager.getMinSmooth();
        double sMax = AimAssistManager.getMaxSmooth();
        this.addRenderableWidget(new AbstractSliderButton(
            centerX - sliderW / 2, startY + gap * 3, sliderW, 20,
            Component.literal(String.format("平滑度: %.0f%%", aimManager.getSmoothness() * 100)),
            (aimManager.getSmoothness() - sMin) / (sMax - sMin)
        ) {
            @Override
            protected void updateMessage() {
                double val = this.value * (sMax - sMin) + sMin;
                aimManager.setSmoothness(val);
                this.setMessage(Component.literal(String.format("平滑度: %.0f%%", aimManager.getSmoothness() * 100)));
            }
            @Override
            protected void applyValue() {
                aimManager.setSmoothness(this.value * (sMax - sMin) + sMin);
            }
        });

        // Hostile only toggle
        this.addRenderableWidget(Button.builder(
            Component.literal(aimManager.isHostileOnly() ? "目标: §c仅敌对生物" : "目标: §e所有生物"),
            button -> {
                aimManager.toggleHostileOnly();
                button.setMessage(Component.literal(aimManager.isHostileOnly() ? "目标: §c仅敌对生物" : "目标: §e所有生物"));
            }
        ).bounds(centerX - sliderW / 2, startY + gap * 4, sliderW / 2 - 2, 20).build());

        this.addRenderableWidget(Button.builder(
            Component.literal(aimManager.isAimEnabled() ? "§b自动对准: 开" : "§7自动对准: 关"),
            button -> {
                aimManager.toggleAimEnabled();
                button.setMessage(Component.literal(
                    aimManager.isAimEnabled() ? "§b自动对准: 开" : "§7自动对准: 关"));
            }
        ).bounds(centerX + 2, startY + gap * 4, sliderW / 2 - 2, 20).build());

        // Auto-attack toggle
        this.addRenderableWidget(Button.builder(
            Component.literal(aimManager.isAutoAttack() ? "§a自动攻击: 开" : "§c自动攻击: 关"),
            button -> {
                aimManager.toggleAutoAttack();
                button.setMessage(Component.literal(aimManager.isAutoAttack() ? "§a自动攻击: 开" : "§c自动攻击: 关"));
            }
        ).bounds(centerX - sliderW / 2, startY + gap * 5, sliderW, 20).build());

        // Reset + Done
        this.addRenderableWidget(Button.builder(
            Component.literal("重置"),
            button -> { aimManager.reset(); this.rebuildWidgets(); }
        ).bounds(centerX - 100, startY + gap * 6 + 5, 95, 20).build());

        this.addRenderableWidget(Button.builder(
            Component.literal("完成"),
            button -> this.onClose()
        ).bounds(centerX + 5, startY + gap * 6 + 5, 95, 20).build());
    }

    @Override
    public void render(GuiGraphics guiGraphics, int mouseX, int mouseY, float partialTick) {
        guiGraphics.drawCenteredString(this.font, this.title, this.width / 2, 20, 0xFFFFFF);

        int centerX = this.width / 2;
        int bottomY = 45 + 24 * 6 + 35;

        guiGraphics.drawCenteredString(this.font,
            "§7使用更强的预测瞄准逻辑锁定附近目标，只有手持武器时才会生效",
            centerX, bottomY, 0xFFFFFF);
        guiGraphics.drawCenteredString(this.font,
            "§e自动对准=是否转视角 | 自动攻击=符合条件时自动近战 | 范围/FOV/平滑度=锁定参数",
            centerX, bottomY + 13, 0xFFFFFF);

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
