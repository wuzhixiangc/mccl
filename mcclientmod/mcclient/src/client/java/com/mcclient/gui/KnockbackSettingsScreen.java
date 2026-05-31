package com.mcclient.gui;

import com.mcclient.KnockbackManager;
import net.minecraft.client.gui.GuiGraphics;
import net.minecraft.client.gui.components.Button;
import net.minecraft.client.gui.components.AbstractSliderButton;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.network.chat.Component;

/**
 * 击退设置界面
 */
public class KnockbackSettingsScreen extends Screen {
    private final Screen parent;
    private final KnockbackManager knockbackManager;
    
    private AbstractSliderButton horizontalSlider;
    private AbstractSliderButton verticalSlider;
    
    public KnockbackSettingsScreen(Screen parent) {
        super(Component.literal("击退设置"));
        this.parent = parent;
        this.knockbackManager = KnockbackManager.getInstance();
    }
    
    @Override
    protected void init() {
        super.init();
        
        int centerX = this.width / 2;
        int startY = this.height / 2 - 60;
        
        // 横向击退滑块
        horizontalSlider = new AbstractSliderButton(
            centerX - 150, startY, 300, 20,
            Component.literal("横向击退: " + knockbackManager.getFormattedHorizontal()),
            (knockbackManager.getHorizontalKnockback() - 0.0) / 2.0
        ) {
            @Override
            protected void updateMessage() {
                double value = this.value * 2.0;
                knockbackManager.setHorizontalKnockback(value);
                this.setMessage(Component.literal("横向击退: " + knockbackManager.getFormattedHorizontal()));
            }
            
            @Override
            protected void applyValue() {
                double value = this.value * 2.0;
                knockbackManager.setHorizontalKnockback(value);
            }
        };
        this.addRenderableWidget(horizontalSlider);
        
        // 纵向击退滑块
        verticalSlider = new AbstractSliderButton(
            centerX - 150, startY + 30, 300, 20,
            Component.literal("纵向击退: " + knockbackManager.getFormattedVertical()),
            (knockbackManager.getVerticalKnockback() - 0.0) / 2.0
        ) {
            @Override
            protected void updateMessage() {
                double value = this.value * 2.0;
                knockbackManager.setVerticalKnockback(value);
                this.setMessage(Component.literal("纵向击退: " + knockbackManager.getFormattedVertical()));
            }
            
            @Override
            protected void applyValue() {
                double value = this.value * 2.0;
                knockbackManager.setVerticalKnockback(value);
            }
        };
        this.addRenderableWidget(verticalSlider);
        
        // 重置按钮
        this.addRenderableWidget(Button.builder(
            Component.literal("重置"),
            button -> {
                knockbackManager.reset();
                this.rebuildWidgets();
            }
        ).bounds(centerX - 100, startY + 65, 95, 20).build());
        
        // 完成按钮
        this.addRenderableWidget(Button.builder(
            Component.literal("完成"),
            button -> this.onClose()
        ).bounds(centerX + 5, startY + 65, 95, 20).build());
    }
    
    @Override
    public void render(GuiGraphics guiGraphics, int mouseX, int mouseY, float partialTick) {
        // 渲染标题
        guiGraphics.drawCenteredString(
            this.font,
            this.title,
            this.width / 2,
            20,
            0xFFFFFF
        );
        
        // 渲染说明文字
        int centerX = this.width / 2;
        int startY = this.height / 2 - 60;
        
        guiGraphics.drawCenteredString(
            this.font,
            "§7调整被攻击时的击退效果",
            centerX,
            startY - 25,
            0xFFFFFF
        );
        
        // 显示当前值说明
        String horizontalInfo = String.format("§7横向: %.2fx (被打时向前的距离)", knockbackManager.getHorizontalKnockback());
        String verticalInfo = String.format("§7纵向: %.2fx (被打时向上的距离)", knockbackManager.getVerticalKnockback());
        
        guiGraphics.drawString(
            this.font,
            horizontalInfo,
            centerX - 150,
            startY - 12,
            0xAAAAAA
        );
        
        guiGraphics.drawString(
            this.font,
            verticalInfo,
            centerX - 150,
            startY + 18,
            0xAAAAAA
        );
        
        // 渲染提示
        guiGraphics.drawCenteredString(
            this.font,
            "§e提示: 0x = 无击退, 1x = 正常, 2x = 双倍击退",
            centerX,
            startY + 95,
            0xFFFFFF
        );
        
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

