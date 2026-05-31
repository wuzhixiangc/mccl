package com.mcclient.gui;

import com.mcclient.SpeedManager;
import net.minecraft.client.gui.GuiGraphics;
import net.minecraft.client.gui.components.AbstractSliderButton;
import net.minecraft.client.gui.components.Button;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.network.chat.Component;

public class SpeedSettingsScreen extends Screen {
    private final Screen parent;
    private final SpeedManager speedManager;

    private static final double MIN = 0.5;
    private static final double MAX = 20.0;
    private static final double RANGE = MAX - MIN;

    public SpeedSettingsScreen(Screen parent) {
        super(Component.literal("速度设置"));
        this.parent = parent;
        this.speedManager = SpeedManager.getInstance();
    }

    @Override
    protected void init() {
        super.init();

        int centerX = this.width / 2;
        int startY = this.height / 2 - 80;

        SpeedManager.SpeedMode currentMode = speedManager.getMode();

        if (currentMode == SpeedManager.SpeedMode.STRAFE) {
            buildStrafeUI(centerX, startY);
        } else {
            buildNormalUI(centerX, startY);
        }

        int btnY = switch (currentMode) {
            case STRAFE -> startY + 55;
            case DIRECT -> startY + 55;
            default -> startY + 30;
        };

        this.addRenderableWidget(Button.builder(
            Component.literal(getModeLabel()),
            button -> {
                speedManager.cycleMode();
                this.rebuildWidgets();
            }
        ).bounds(centerX - 150, btnY, 145, 20).build());

        this.addRenderableWidget(Button.builder(
            Component.literal(speedManager.isEnabled() ? "§a已启用" : "§c已禁用"),
            button -> {
                speedManager.toggleEnabled();
                button.setMessage(Component.literal(speedManager.isEnabled() ? "§a已启用" : "§c已禁用"));
            }
        ).bounds(centerX + 5, btnY, 145, 20).build());

        this.addRenderableWidget(Button.builder(
            Component.literal("重置"),
            button -> {
                speedManager.reset();
                this.rebuildWidgets();
            }
        ).bounds(centerX - 100, btnY + 30, 95, 20).build());

        this.addRenderableWidget(Button.builder(
            Component.literal("完成"),
            button -> this.onClose()
        ).bounds(centerX + 5, btnY + 30, 95, 20).build());
    }

    private void buildNormalUI(int centerX, int startY) {
        this.addRenderableWidget(new AbstractSliderButton(
            centerX - 150, startY, 300, 20,
            Component.literal("移动速度: " + speedManager.getFormattedSpeed()),
            (speedManager.getRawSpeedMultiplier() - MIN) / RANGE
        ) {
            @Override
            protected void updateMessage() {
                double val = this.value * RANGE + MIN;
                speedManager.setSpeedMultiplier(val);
                this.setMessage(Component.literal("移动速度: " + speedManager.getFormattedSpeed()));
            }

            @Override
            protected void applyValue() {
                double val = this.value * RANGE + MIN;
                speedManager.setSpeedMultiplier(val);
            }
        });

        if (speedManager.getMode() == SpeedManager.SpeedMode.DIRECT) {
            this.addRenderableWidget(Button.builder(
                Component.literal(speedManager.isDirectFlyEnabled() ? "§aSpace上飞: 开" : "§cSpace上飞: 关"),
                button -> {
                    speedManager.toggleDirectFly();
                    button.setMessage(Component.literal(
                        speedManager.isDirectFlyEnabled() ? "§aSpace上飞: 开" : "§cSpace上飞: 关"));
                }
            ).bounds(centerX - 150, startY + 25, 145, 20).build());

            this.addRenderableWidget(Button.builder(
                Component.literal(speedManager.isDirectDownFlyEnabled() ? "§aShift下飞: 开" : "§cShift下飞: 关"),
                button -> {
                    speedManager.toggleDirectDownFly();
                    button.setMessage(Component.literal(
                        speedManager.isDirectDownFlyEnabled() ? "§aShift下飞: 开" : "§cShift下飞: 关"));
                }
            ).bounds(centerX + 5, startY + 25, 145, 20).build());
        }
    }

    private void buildStrafeUI(int centerX, int startY) {
        double minT = SpeedManager.getMinTimer();
        double maxT = SpeedManager.getMaxTimer();
        double rangeT = maxT - minT;

        // Row 1: Timer slider + Timer toggle
        this.addRenderableWidget(new AbstractSliderButton(
            centerX - 150, startY, 220, 20,
            Component.literal(String.format("Timer: %.3fx", speedManager.getTimerSpeed())),
            (speedManager.getTimerSpeed() - minT) / rangeT
        ) {
            @Override
            protected void updateMessage() {
                double val = this.value * rangeT + minT;
                speedManager.setTimerSpeed(val);
                this.setMessage(Component.literal(String.format("Timer: %.3fx", speedManager.getTimerSpeed())));
            }

            @Override
            protected void applyValue() {
                double val = this.value * rangeT + minT;
                speedManager.setTimerSpeed(val);
            }
        });

        this.addRenderableWidget(Button.builder(
            Component.literal(speedManager.isTimerEnabled() ? "§aTimer开" : "§cTimer关"),
            button -> {
                speedManager.toggleTimer();
                button.setMessage(Component.literal(speedManager.isTimerEnabled() ? "§aTimer开" : "§cTimer关"));
            }
        ).bounds(centerX + 75, startY, 75, 20).build());

        // Row 2: Strafe multiplier slider + Strafe toggle
        double minS = SpeedManager.getMinStrafe();
        double maxS = SpeedManager.getMaxStrafe();
        double rangeS = maxS - minS;

        this.addRenderableWidget(new AbstractSliderButton(
            centerX - 150, startY + 25, 220, 20,
            Component.literal(String.format("Strafe倍率: %.2fx", speedManager.getStrafeSpeed())),
            (speedManager.getStrafeSpeed() - minS) / rangeS
        ) {
            @Override
            protected void updateMessage() {
                double val = this.value * rangeS + minS;
                speedManager.setStrafeSpeed(val);
                this.setMessage(Component.literal(String.format("Strafe倍率: %.2fx", speedManager.getStrafeSpeed())));
            }

            @Override
            protected void applyValue() {
                double val = this.value * rangeS + minS;
                speedManager.setStrafeSpeed(val);
            }
        });

        this.addRenderableWidget(Button.builder(
            Component.literal(speedManager.isStrafeEnabled() ? "§aStrafe开" : "§cStrafe关"),
            button -> {
                speedManager.toggleStrafe();
                button.setMessage(Component.literal(speedManager.isStrafeEnabled() ? "§aStrafe开" : "§cStrafe关"));
            }
        ).bounds(centerX + 75, startY + 25, 75, 20).build());

        // Row 3: BHop
        this.addRenderableWidget(Button.builder(
            Component.literal(speedManager.isBhopEnabled() ? "§aBHop: 开 (自动跳跃冲刺)" : "§cBHop: 关"),
            button -> {
                speedManager.toggleBhop();
                button.setMessage(Component.literal(speedManager.isBhopEnabled() ? "§aBHop: 开 (自动跳跃冲刺)" : "§cBHop: 关"));
            }
        ).bounds(centerX - 150, startY + 50, 300, 14).build());
    }

    private String getModeLabel() {
        return switch (speedManager.getMode()) {
            case ATTRIBUTE -> "§b模式: 属性修改";
            case DIRECT -> "§e模式: 直接速度";
            case STRAFE -> "§6模式: 2b2t";
        };
    }

    @Override
    public void render(GuiGraphics guiGraphics, int mouseX, int mouseY, float partialTick) {
        int centerX = this.width / 2;
        int startY = this.height / 2 - 80;

        guiGraphics.drawCenteredString(this.font, this.title, centerX, 20, 0xFFFFFF);

        String info = String.format("§7当前: %s [%s]", speedManager.getFormattedSpeed(), speedManager.getModeShort());
        guiGraphics.drawString(this.font, info, centerX - 150, startY - 12, 0xAAAAAA);

        SpeedManager.SpeedMode mode = speedManager.getMode();
        int helpY = (mode == SpeedManager.SpeedMode.STRAFE) ? startY + 120 : startY + 75;

        switch (mode) {
            case ATTRIBUTE -> guiGraphics.drawCenteredString(this.font,
                "§b属性修改§7: 通过游戏属性加速，普通服务器推荐", centerX, helpY, 0xFFFFFF);
            case DIRECT -> guiGraphics.drawCenteredString(this.font,
                "§e直接速度§7: 直接修改位置；可开启 Space 上飞 与 Shift 下飞", centerX, helpY, 0xFFFFFF);
            case STRAFE -> {
                guiGraphics.drawCenteredString(this.font,
                    "§6Timer§7=微调tick频率 §6Strafe§7=缩放移动向量(保留原方向)", centerX, helpY, 0xFFFFFF);
                guiGraphics.drawCenteredString(this.font,
                    "§a推荐Timer≤1.04 + BHop | Strafe低倍率(≤1.1)慎用", centerX, helpY + 13, 0xFFFFFF);
            }
        }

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
