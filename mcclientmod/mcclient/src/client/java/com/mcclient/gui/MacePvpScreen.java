package com.mcclient.gui;

import com.mcclient.MacePvpManager;
import net.minecraft.client.gui.GuiGraphics;
import net.minecraft.client.gui.components.AbstractSliderButton;
import net.minecraft.client.gui.components.Button;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.network.chat.Component;

public class MacePvpScreen extends Screen {
    private final Screen parent;
    private final MacePvpManager manager;

    public MacePvpScreen(Screen parent) {
        super(Component.literal("自动重锤PvP设置"));
        this.parent = parent;
        this.manager = MacePvpManager.getInstance();
    }

    @Override
    protected void init() {
        super.init();

        int centerX = this.width / 2;
        int startY = 42;
        int sliderW = 300;
        int gap = 24;

        this.addRenderableWidget(Button.builder(
            Component.literal(manager.isEnabled() ? "§a自动重锤PvP: 已启用" : "§c自动重锤PvP: 已禁用"),
            button -> {
                manager.toggleEnabled();
                button.setMessage(Component.literal(
                    manager.isEnabled() ? "§a自动重锤PvP: 已启用" : "§c自动重锤PvP: 已禁用"));
            }
        ).bounds(centerX - sliderW / 2, startY, sliderW, 20).build());

        double rangeMin = MacePvpManager.getMinRange();
        double rangeMax = MacePvpManager.getMaxRange();
        this.addRenderableWidget(new AbstractSliderButton(
            centerX - sliderW / 2, startY + gap, sliderW, 20,
            Component.literal(String.format("范围: %.1f 格", manager.getRange())),
            (manager.getRange() - rangeMin) / (rangeMax - rangeMin)
        ) {
            @Override
            protected void updateMessage() {
                double val = this.value * (rangeMax - rangeMin) + rangeMin;
                manager.setRange(val);
                this.setMessage(Component.literal(String.format("范围: %.1f 格", manager.getRange())));
            }

            @Override
            protected void applyValue() {
                manager.setRange(this.value * (rangeMax - rangeMin) + rangeMin);
            }
        });

        double fovMin = MacePvpManager.getMinFov();
        double fovMax = MacePvpManager.getMaxFov();
        this.addRenderableWidget(new AbstractSliderButton(
            centerX - sliderW / 2, startY + gap * 2, sliderW, 20,
            Component.literal(String.format("视野角度: %.0f°", manager.getFov())),
            (manager.getFov() - fovMin) / (fovMax - fovMin)
        ) {
            @Override
            protected void updateMessage() {
                double val = this.value * (fovMax - fovMin) + fovMin;
                manager.setFov(val);
                this.setMessage(Component.literal(String.format("视野角度: %.0f°", manager.getFov())));
            }

            @Override
            protected void applyValue() {
                manager.setFov(this.value * (fovMax - fovMin) + fovMin);
            }
        });

        double smoothMin = MacePvpManager.getMinSmooth();
        double smoothMax = MacePvpManager.getMaxSmooth();
        this.addRenderableWidget(new AbstractSliderButton(
            centerX - sliderW / 2, startY + gap * 3, sliderW, 20,
            Component.literal(String.format("平滑度: %.0f%%", manager.getSmoothness() * 100)),
            (manager.getSmoothness() - smoothMin) / (smoothMax - smoothMin)
        ) {
            @Override
            protected void updateMessage() {
                double val = this.value * (smoothMax - smoothMin) + smoothMin;
                manager.setSmoothness(val);
                this.setMessage(Component.literal(String.format("平滑度: %.0f%%", manager.getSmoothness() * 100)));
            }

            @Override
            protected void applyValue() {
                manager.setSmoothness(this.value * (smoothMax - smoothMin) + smoothMin);
            }
        });

        double fallMin = MacePvpManager.getMinFall();
        double fallMax = MacePvpManager.getMaxFall();
        this.addRenderableWidget(new AbstractSliderButton(
            centerX - sliderW / 2, startY + gap * 4, sliderW, 20,
            Component.literal(String.format("最小重击落差: %.1f", manager.getMinFallDistance())),
            (manager.getMinFallDistance() - fallMin) / (fallMax - fallMin)
        ) {
            @Override
            protected void updateMessage() {
                double val = this.value * (fallMax - fallMin) + fallMin;
                manager.setMinFallDistance(val);
                this.setMessage(Component.literal(
                    String.format("最小重击落差: %.1f", manager.getMinFallDistance())));
            }

            @Override
            protected void applyValue() {
                manager.setMinFallDistance(this.value * (fallMax - fallMin) + fallMin);
            }
        });

        double teleportMin = MacePvpManager.getMinTeleportHeight();
        double teleportMax = MacePvpManager.getMaxTeleportHeight();
        this.addRenderableWidget(new AbstractSliderButton(
            centerX - sliderW / 2, startY + gap * 5, sliderW, 20,
            Component.literal(String.format("左砸高度: %.1f", manager.getTeleportSmashHeight())),
            (manager.getTeleportSmashHeight() - teleportMin) / (teleportMax - teleportMin)
        ) {
            @Override
            protected void updateMessage() {
                double val = this.value * (teleportMax - teleportMin) + teleportMin;
                manager.setTeleportSmashHeight(val);
                this.setMessage(Component.literal(
                    String.format("左砸高度: %.1f", manager.getTeleportSmashHeight())));
            }

            @Override
            protected void applyValue() {
                manager.setTeleportSmashHeight(this.value * (teleportMax - teleportMin) + teleportMin);
            }
        });

        double teleportSpeedMin = MacePvpManager.getMinTeleportSpeed();
        double teleportSpeedMax = MacePvpManager.getMaxTeleportSpeed();
        this.addRenderableWidget(new AbstractSliderButton(
            centerX - sliderW / 2, startY + gap * 6, sliderW, 20,
            Component.literal(String.format("左砸速度: %.2f", manager.getTeleportSmashSpeed())),
            (manager.getTeleportSmashSpeed() - teleportSpeedMin) / (teleportSpeedMax - teleportSpeedMin)
        ) {
            @Override
            protected void updateMessage() {
                double val = this.value * (teleportSpeedMax - teleportSpeedMin) + teleportSpeedMin;
                manager.setTeleportSmashSpeed(val);
                this.setMessage(Component.literal(
                    String.format("左砸速度: %.2f", manager.getTeleportSmashSpeed())));
            }

            @Override
            protected void applyValue() {
                manager.setTeleportSmashSpeed(this.value * (teleportSpeedMax - teleportSpeedMin) + teleportSpeedMin);
            }
        });

        this.addRenderableWidget(Button.builder(
            Component.literal(manager.isFallbackNormalHit() ? "§a补刀模式: 开" : "§c补刀模式: 关"),
            button -> {
                manager.toggleFallbackNormalHit();
                button.setMessage(Component.literal(
                    manager.isFallbackNormalHit() ? "§a补刀模式: 开" : "§c补刀模式: 关"));
            }
        ).bounds(centerX - sliderW / 2, startY + gap * 7, sliderW, 20).build());

        this.addRenderableWidget(Button.builder(
            Component.literal(manager.isAttackEntities() ? "§6目标: 玩家+实体" : "§9目标: 仅玩家"),
            button -> {
                manager.toggleAttackEntities();
                button.setMessage(Component.literal(
                    manager.isAttackEntities() ? "§6目标: 玩家+实体" : "§9目标: 仅玩家"));
            }
        ).bounds(centerX - sliderW / 2, startY + gap * 8, sliderW / 2 - 2, 20).build());

        this.addRenderableWidget(Button.builder(
            Component.literal(manager.isLeftClickTeleportSmash() ? "§c左键瞬砸: 开" : "§7左键瞬砸: 关"),
            button -> {
                manager.toggleLeftClickTeleportSmash();
                button.setMessage(Component.literal(
                    manager.isLeftClickTeleportSmash() ? "§c左键瞬砸: 开" : "§7左键瞬砸: 关"));
            }
        ).bounds(centerX + 2, startY + gap * 8, sliderW / 2 - 2, 20).build());

        this.addRenderableWidget(Button.builder(
            Component.literal(manager.isAccumulationMode() ? "§5累积模式: 开" : "§8累积模式: 关"),
            button -> {
                manager.toggleAccumulationMode();
                button.setMessage(Component.literal(
                    manager.isAccumulationMode() ? "§5累积模式: 开" : "§8累积模式: 关"));
            }
        ).bounds(centerX - sliderW / 2, startY + gap * 9, sliderW, 20).build());

        this.addRenderableWidget(Button.builder(
            Component.literal("重置"),
            button -> {
                manager.reset();
                this.rebuildWidgets();
            }
        ).bounds(centerX - 100, startY + gap * 10 + 5, 95, 20).build());

        this.addRenderableWidget(Button.builder(
            Component.literal("完成"),
            button -> this.onClose()
        ).bounds(centerX + 5, startY + gap * 10 + 5, 95, 20).build());
    }

    @Override
    public void render(GuiGraphics guiGraphics, int mouseX, int mouseY, float partialTick) {
        guiGraphics.drawCenteredString(this.font, this.title, this.width / 2, 18, 0xFFFFFF);

        int centerX = this.width / 2;
        int bottomY = 42 + 24 * 10 + 34;

        guiGraphics.drawCenteredString(this.font,
            "§7自动重锤不再自动对准，建议配合 K 的瞄准辅助使用，可选仅打玩家或连其他实体一起打",
            centerX, bottomY, 0xFFFFFF);
        guiGraphics.drawCenteredString(this.font,
            "§d左砸=每次左键时只在原地纵向分段传送，高度超过 10 时按 10 一段发送",
            centerX, bottomY + 13, 0xFFFFFF);
        guiGraphics.drawCenteredString(this.font,
            "§e左砸高度/速度=左键重击用的纵向传送参数；补刀模式只影响普通非左砸攻击",
            centerX, bottomY + 26, 0xFFFFFF);
        guiGraphics.drawCenteredString(this.font,
            "§5累积模式=持续小步上升攒高度，接近可打时快速下砸；未达到重击条件前不会先出普通锤",
            centerX, bottomY + 39, 0xFFFFFF);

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
