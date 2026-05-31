package com.mcclient.gui;

import com.mcclient.SelfThrowManager;
import net.minecraft.client.gui.GuiGraphics;
import net.minecraft.client.gui.components.AbstractSliderButton;
import net.minecraft.client.gui.components.Button;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.network.chat.Component;

public class SelfThrowScreen extends Screen {
    private final Screen parent;
    private final SelfThrowManager manager;

    public SelfThrowScreen(Screen parent) {
        super(Component.literal("自投掷设置"));
        this.parent = parent;
        this.manager = SelfThrowManager.getInstance();
    }

    @Override
    protected void init() {
        super.init();

        int centerX = this.width / 2;
        int startY = 34;
        int sliderW = 300;
        int gap = 24;

        this.addRenderableWidget(Button.builder(
            Component.literal(manager.isEnabled() ? "§a自投掷: 已启用" : "§c自投掷: 已禁用"),
            button -> {
                manager.toggleEnabled();
                button.setMessage(Component.literal(
                    manager.isEnabled() ? "§a自投掷: 已启用" : "§c自投掷: 已禁用"));
            }
        ).bounds(centerX - sliderW / 2, startY, sliderW, 20).build());

        double powerMin = SelfThrowManager.getMinPower();
        double powerMax = SelfThrowManager.getMaxPower();
        this.addRenderableWidget(new AbstractSliderButton(
            centerX - sliderW / 2, startY + gap, sliderW, 20,
            Component.literal(String.format("发射强度: %.2f", manager.getLaunchPower())),
            (manager.getLaunchPower() - powerMin) / (powerMax - powerMin)
        ) {
            @Override
            protected void updateMessage() {
                double value = this.value * (powerMax - powerMin) + powerMin;
                manager.setLaunchPower(value);
                this.setMessage(Component.literal(String.format("发射强度: %.2f", manager.getLaunchPower())));
            }

            @Override
            protected void applyValue() {
                manager.setLaunchPower(this.value * (powerMax - powerMin) + powerMin);
            }
        });

        double gravMin = SelfThrowManager.getMinGravity();
        double gravMax = SelfThrowManager.getMaxGravity();
        this.addRenderableWidget(new AbstractSliderButton(
            centerX - sliderW / 2, startY + gap * 2, sliderW, 20,
            Component.literal(String.format("重力倍率: %.2f", manager.getGravityScale())),
            (manager.getGravityScale() - gravMin) / (gravMax - gravMin)
        ) {
            @Override
            protected void updateMessage() {
                double value = this.value * (gravMax - gravMin) + gravMin;
                manager.setGravityScale(value);
                this.setMessage(Component.literal(String.format("重力倍率: %.2f", manager.getGravityScale())));
            }

            @Override
            protected void applyValue() {
                manager.setGravityScale(this.value * (gravMax - gravMin) + gravMin);
            }
        });

        double bounceMin = SelfThrowManager.getMinBounce();
        double bounceMax = SelfThrowManager.getMaxBounce();
        this.addRenderableWidget(new AbstractSliderButton(
            centerX - sliderW / 2, startY + gap * 3, sliderW, 20,
            Component.literal(String.format("反弹保留: %.0f%%", manager.getBounceRetention() * 100)),
            (manager.getBounceRetention() - bounceMin) / (bounceMax - bounceMin)
        ) {
            @Override
            protected void updateMessage() {
                double value = this.value * (bounceMax - bounceMin) + bounceMin;
                manager.setBounceRetention(value);
                this.setMessage(Component.literal(
                    String.format("反弹保留: %.0f%%", manager.getBounceRetention() * 100)));
            }

            @Override
            protected void applyValue() {
                manager.setBounceRetention(this.value * (bounceMax - bounceMin) + bounceMin);
            }
        });

        double dragMin = SelfThrowManager.getMinDrag();
        double dragMax = SelfThrowManager.getMaxDrag();
        this.addRenderableWidget(new AbstractSliderButton(
            centerX - sliderW / 2, startY + gap * 4, sliderW, 20,
            Component.literal(String.format("空气阻尼: %.3f", manager.getAirDrag())),
            (manager.getAirDrag() - dragMin) / (dragMax - dragMin)
        ) {
            @Override
            protected void updateMessage() {
                double value = this.value * (dragMax - dragMin) + dragMin;
                manager.setAirDrag(value);
                this.setMessage(Component.literal(String.format("空气阻尼: %.3f", manager.getAirDrag())));
            }

            @Override
            protected void applyValue() {
                manager.setAirDrag(this.value * (dragMax - dragMin) + dragMin);
            }
        });

        int ticksMin = SelfThrowManager.getMinTicks();
        int ticksMax = SelfThrowManager.getMaxTicks();
        this.addRenderableWidget(new AbstractSliderButton(
            centerX - sliderW / 2, startY + gap * 5, sliderW, 20,
            Component.literal(String.format("最长持续: %d tick", manager.getMaxActiveTicks())),
            (double) (manager.getMaxActiveTicks() - ticksMin) / (ticksMax - ticksMin)
        ) {
            @Override
            protected void updateMessage() {
                int value = (int) Math.round(this.value * (ticksMax - ticksMin) + ticksMin);
                manager.setMaxActiveTicks(value);
                this.setMessage(Component.literal(String.format("最长持续: %d tick", manager.getMaxActiveTicks())));
            }

            @Override
            protected void applyValue() {
                manager.setMaxActiveTicks((int) Math.round(this.value * (ticksMax - ticksMin) + ticksMin));
            }
        });

        this.addRenderableWidget(Button.builder(
            Component.literal(manager.isAutoBounce() ? "§a自动反弹: 开" : "§c自动反弹: 关"),
            button -> {
                manager.toggleAutoBounce();
                button.setMessage(Component.literal(
                    manager.isAutoBounce() ? "§a自动反弹: 开" : "§c自动反弹: 关"));
            }
        ).bounds(centerX - sliderW / 2, startY + gap * 6, sliderW / 2 - 2, 20).build());

        this.addRenderableWidget(Button.builder(
            Component.literal(manager.isPreserveAimDirection() ? "§a沿准星发射: 开" : "§c沿准星发射: 关"),
            button -> {
                manager.togglePreserveAimDirection();
                button.setMessage(Component.literal(
                    manager.isPreserveAimDirection() ? "§a沿准星发射: 开" : "§c沿准星发射: 关"));
            }
        ).bounds(centerX + 2, startY + gap * 6, sliderW / 2 - 2, 20).build());

        this.addRenderableWidget(Button.builder(
            Component.literal("立即投掷自己"),
            button -> manager.launch()
        ).bounds(centerX - sliderW / 2, startY + gap * 7, sliderW, 20).build());

        this.addRenderableWidget(Button.builder(
            Component.literal("重置"),
            button -> {
                manager.reset();
                this.rebuildWidgets();
            }
        ).bounds(centerX - 100, startY + gap * 8 + 4, 95, 20).build());

        this.addRenderableWidget(Button.builder(
            Component.literal("完成"),
            button -> this.onClose()
        ).bounds(centerX + 5, startY + gap * 8 + 4, 95, 20).build());
    }

    @Override
    public void render(GuiGraphics guiGraphics, int mouseX, int mouseY, float partialTick) {
        guiGraphics.drawCenteredString(this.font, this.title, this.width / 2, 16, 0xFFFFFF);

        int centerX = this.width / 2;
        int bottomY = 34 + 24 * 8 + 34;
        guiGraphics.drawCenteredString(this.font,
            "§7使用轻量物理模拟自己的速度、重力、阻尼和反弹，尽量在服务器上表现为“球”",
            centerX, bottomY, 0xFFFFFF);
        guiGraphics.drawCenteredString(this.font,
            "§eY 可直接立即投掷自己；在水、岩浆、鞘翅、载具或灵魂模式下会自动停止",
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
