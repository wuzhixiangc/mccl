package com.mcclient.gui;

import com.mcclient.CrystalPvpManager;
import net.minecraft.client.gui.GuiGraphics;
import net.minecraft.client.gui.components.AbstractSliderButton;
import net.minecraft.client.gui.components.Button;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.network.chat.Component;

public class CrystalPvpScreen extends Screen {
    private final Screen parent;
    private final CrystalPvpManager manager;

    public CrystalPvpScreen(Screen parent) {
        super(Component.literal("水晶PvP设置"));
        this.parent = parent;
        this.manager = CrystalPvpManager.getInstance();
    }

    private String getPositionLabel() {
        if (!manager.isAutoPosition()) return "§c走位";
        if (manager.isPearlPosition()) return "§5珍珠";
        return "§a瞬移";
    }

    private void cyclePositionMode(Button b) {
        if (!manager.isAutoPosition()) {
            manager.toggleAutoPosition();
            manager.setPearlPosition(false);
        } else if (!manager.isPearlPosition()) {
            manager.setPearlPosition(true);
        } else {
            manager.toggleAutoPosition();
            manager.setPearlPosition(false);
        }
        b.setMessage(Component.literal(getPositionLabel()));
    }

    private String getExtremeLabel() {
        return manager.isExtremeEnabled() ? "§d;离谱:" + manager.getExtremeModeLabel() : "§7;离谱:关";
    }

    @Override
    protected void init() {
        super.init();
        int cx = this.width / 2;
        int y = this.height / 2 - 110;
        int w = 145;

        // Row 1: Enable + AutoAttack + AutoPlace + AutoBreak + AutoTotem + AutoReplenish
        this.addRenderableWidget(Button.builder(
            Component.literal(manager.isEnabled() ? "§a开启" : "§c关闭"),
            b -> { manager.toggleEnabled(); b.setMessage(Component.literal(manager.isEnabled() ? "§a开启" : "§c关闭")); }
        ).bounds(cx - 152, y, 46, 20).build());

        this.addRenderableWidget(Button.builder(
            Component.literal(manager.isAutoAttack() ? "§a击飞" : "§c击飞"),
            b -> { manager.toggleAutoAttack(); b.setMessage(Component.literal(manager.isAutoAttack() ? "§a击飞" : "§c击飞")); }
        ).bounds(cx - 102, y, 46, 20).build());

        this.addRenderableWidget(Button.builder(
            Component.literal(manager.isAutoPlace() ? "§a放置" : "§c放置"),
            b -> { manager.toggleAutoPlace(); b.setMessage(Component.literal(manager.isAutoPlace() ? "§a放置" : "§c放置")); }
        ).bounds(cx - 52, y, 46, 20).build());

        this.addRenderableWidget(Button.builder(
            Component.literal(manager.isAutoBreak() ? "§a打破" : "§c打破"),
            b -> { manager.toggleAutoBreak(); b.setMessage(Component.literal(manager.isAutoBreak() ? "§a打破" : "§c打破")); }
        ).bounds(cx - 2, y, 46, 20).build());

        this.addRenderableWidget(Button.builder(
            Component.literal(manager.isAutoTotem() ? "§a图腾" : "§c图腾"),
            b -> { manager.toggleAutoTotem(); b.setMessage(Component.literal(manager.isAutoTotem() ? "§a图腾" : "§c图腾")); }
        ).bounds(cx + 48, y, 46, 20).build());

        this.addRenderableWidget(Button.builder(
            Component.literal(manager.isAutoReplenish() ? "§a补货" : "§c补货"),
            b -> { manager.toggleAutoReplenish(); b.setMessage(Component.literal(manager.isAutoReplenish() ? "§a补货" : "§c补货")); }
        ).bounds(cx + 98, y, 54, 20).build());

        y += 25;

        // Row 2: Place Range + Break Range
        this.addRenderableWidget(new AbstractSliderButton(
            cx - 152, y, w, 20,
            Component.literal(String.format("放置距离: %.1f", manager.getPlaceRange())),
            (manager.getPlaceRange() - 1.0) / 9.0
        ) {
            @Override protected void updateMessage() {
                double v = this.value * 9.0 + 1.0;
                manager.setPlaceRange(v);
                this.setMessage(Component.literal(String.format("放置距离: %.1f", manager.getPlaceRange())));
            }
            @Override protected void applyValue() {
                manager.setPlaceRange(this.value * 9.0 + 1.0);
            }
        });

        this.addRenderableWidget(new AbstractSliderButton(
            cx + 7, y, w, 20,
            Component.literal(String.format("打破距离: %.1f", manager.getBreakRange())),
            (manager.getBreakRange() - 1.0) / 9.0
        ) {
            @Override protected void updateMessage() {
                double v = this.value * 9.0 + 1.0;
                manager.setBreakRange(v);
                this.setMessage(Component.literal(String.format("打破距离: %.1f", manager.getBreakRange())));
            }
            @Override protected void applyValue() {
                manager.setBreakRange(this.value * 9.0 + 1.0);
            }
        });

        y += 25;

        // Row 3: Min Damage + Max Self Damage
        this.addRenderableWidget(new AbstractSliderButton(
            cx - 152, y, w, 20,
            Component.literal(String.format("最低伤害: %.1f", manager.getMinDamage())),
            manager.getMinDamage() / 40.0
        ) {
            @Override protected void updateMessage() {
                manager.setMinDamage(this.value * 40.0);
                this.setMessage(Component.literal(String.format("最低伤害: %.1f", manager.getMinDamage())));
            }
            @Override protected void applyValue() {
                manager.setMinDamage(this.value * 40.0);
            }
        });

        this.addRenderableWidget(new AbstractSliderButton(
            cx + 7, y, w, 20,
            Component.literal(String.format("自伤上限: %.1f", manager.getMaxSelfDamage())),
            manager.getMaxSelfDamage() / 40.0
        ) {
            @Override protected void updateMessage() {
                manager.setMaxSelfDamage(this.value * 40.0);
                this.setMessage(Component.literal(String.format("自伤上限: %.1f", manager.getMaxSelfDamage())));
            }
            @Override protected void applyValue() {
                manager.setMaxSelfDamage(this.value * 40.0);
            }
        });

        y += 25;

        // Row 4: Target Range + FacePlace Health
        this.addRenderableWidget(new AbstractSliderButton(
            cx - 152, y, w, 20,
            Component.literal(String.format("目标范围: %.1f", manager.getTargetRange())),
            (manager.getTargetRange() - 3.0) / 27.0
        ) {
            @Override protected void updateMessage() {
                manager.setTargetRange(this.value * 27.0 + 3.0);
                this.setMessage(Component.literal(String.format("目标范围: %.1f", manager.getTargetRange())));
            }
            @Override protected void applyValue() {
                manager.setTargetRange(this.value * 27.0 + 3.0);
            }
        });

        this.addRenderableWidget(new AbstractSliderButton(
            cx + 7, y, w, 20,
            Component.literal(String.format("贴脸血量: %.1f", manager.getFacePlaceHealth())),
            (manager.getFacePlaceHealth() - 1.0) / 39.0
        ) {
            @Override protected void updateMessage() {
                manager.setFacePlaceHealth(this.value * 39.0 + 1.0);
                this.setMessage(Component.literal(String.format("贴脸血量: %.1f", manager.getFacePlaceHealth())));
            }
            @Override protected void applyValue() {
                manager.setFacePlaceHealth(this.value * 39.0 + 1.0);
            }
        });

        y += 25;

        // Row 5: AntiSuicide + FacePlace + AutoObsidian + AutoPosition + AutoAnchor
        this.addRenderableWidget(Button.builder(
            Component.literal(manager.isAntiSuicide() ? "§a防自杀" : "§c防自杀"),
            b -> { manager.toggleAntiSuicide(); b.setMessage(Component.literal(manager.isAntiSuicide() ? "§a防自杀" : "§c防自杀")); }
        ).bounds(cx - 152, y, 55, 20).build());

        this.addRenderableWidget(Button.builder(
            Component.literal(manager.isFacePlace() ? "§a贴脸" : "§c贴脸"),
            b -> { manager.toggleFacePlace(); b.setMessage(Component.literal(manager.isFacePlace() ? "§a贴脸" : "§c贴脸")); }
        ).bounds(cx - 93, y, 50, 20).build());

        this.addRenderableWidget(Button.builder(
            Component.literal(manager.isAutoObsidian() ? "§a补黑曜" : "§c补黑曜"),
            b -> { manager.toggleAutoObsidian(); b.setMessage(Component.literal(manager.isAutoObsidian() ? "§a补黑曜" : "§c补黑曜")); }
        ).bounds(cx - 39, y, 55, 20).build());

        this.addRenderableWidget(Button.builder(
            Component.literal(getPositionLabel()),
            this::cyclePositionMode
        ).bounds(cx + 20, y, 50, 20).build());

        this.addRenderableWidget(Button.builder(
            Component.literal(manager.isAutoAnchor() ? "§a重生锚" : "§c重生锚"),
            b -> { manager.toggleAutoAnchor(); b.setMessage(Component.literal(manager.isAutoAnchor() ? "§a重生锚" : "§c重生锚")); }
        ).bounds(cx + 74, y, 78, 20).build());

        y += 25;

        // Row 6: AutoDefend + Aggressive + NoKBMode + HideExplosion
        this.addRenderableWidget(Button.builder(
            Component.literal(manager.isAutoDefend() ? "§a自动防御" : "§c自动防御"),
            b -> { manager.toggleAutoDefend(); b.setMessage(Component.literal(manager.isAutoDefend() ? "§a自动防御" : "§c自动防御")); }
        ).bounds(cx - 152, y, 75, 20).build());

        this.addRenderableWidget(Button.builder(
            Component.literal(manager.isAggressive() ? "§c激进" : "§7激进"),
            b -> { manager.toggleAggressive(); b.setMessage(Component.literal(manager.isAggressive() ? "§c激进" : "§7激进")); }
        ).bounds(cx - 73, y, 54, 20).build());

        this.addRenderableWidget(Button.builder(
            Component.literal(manager.isNoKBMode() ? "§a抗击退" : "§c抗击退"),
            b -> { manager.toggleNoKBMode(); b.setMessage(Component.literal(manager.isNoKBMode() ? "§a抗击退" : "§c抗击退")); }
        ).bounds(cx - 15, y, 62, 20).build());

        this.addRenderableWidget(Button.builder(
            Component.literal(manager.isHideExplosion() ? "§a隐藏爆炸特效" : "§c隐藏爆炸特效"),
            b -> { manager.toggleHideExplosion(); b.setMessage(Component.literal(manager.isHideExplosion() ? "§a隐藏爆炸特效" : "§c隐藏爆炸特效")); }
        ).bounds(cx + 51, y, 101, 20).build());

        y += 25;

        // Row 7: PlaceDelay + BreakDelay
        this.addRenderableWidget(new AbstractSliderButton(
            cx - 152, y, w, 20,
            Component.literal("放延迟:" + manager.getPlaceDelay()),
            manager.getPlaceDelay() / 20.0
        ) {
            @Override protected void updateMessage() {
                manager.setPlaceDelay((int) Math.round(this.value * 20));
                this.setMessage(Component.literal("放延迟:" + manager.getPlaceDelay()));
            }
            @Override protected void applyValue() {
                manager.setPlaceDelay((int) Math.round(this.value * 20));
            }
        });

        this.addRenderableWidget(new AbstractSliderButton(
            cx + 7, y, w, 20,
            Component.literal("破延迟:" + manager.getBreakDelay()),
            manager.getBreakDelay() / 20.0
        ) {
            @Override protected void updateMessage() {
                manager.setBreakDelay((int) Math.round(this.value * 20));
                this.setMessage(Component.literal("破延迟:" + manager.getBreakDelay()));
            }
            @Override protected void applyValue() {
                manager.setBreakDelay((int) Math.round(this.value * 20));
            }
        });

        y += 25;

        // Row 8: AutoGapple toggle + Gapple Health slider
        this.addRenderableWidget(Button.builder(
            Component.literal(manager.isAutoGapple() ? "§a自动金苹果" : "§c自动金苹果"),
            b -> { manager.toggleAutoGapple(); b.setMessage(Component.literal(manager.isAutoGapple() ? "§a自动金苹果" : "§c自动金苹果")); }
        ).bounds(cx - 152, y, w, 20).build());

        this.addRenderableWidget(new AbstractSliderButton(
            cx + 7, y, w, 20,
            Component.literal(String.format("吃苹果血量: %.1f", manager.getGappleHealth())),
            (manager.getGappleHealth() - 1.0) / 39.0
        ) {
            @Override protected void updateMessage() {
                manager.setGappleHealth(this.value * 39.0 + 1.0);
                this.setMessage(Component.literal(String.format("吃苹果血量: %.1f", manager.getGappleHealth())));
            }
            @Override protected void applyValue() {
                manager.setGappleHealth(this.value * 39.0 + 1.0);
            }
        });

        y += 30;

        // Row 9: Extreme CPVP mode, same cycle as the semicolon key
        this.addRenderableWidget(Button.builder(
            Component.literal(getExtremeLabel()),
            b -> { manager.cycleExtremeMode(); b.setMessage(Component.literal(getExtremeLabel())); }
        ).bounds(cx - 152, y, 304, 20).build());

        y += 25;

        // Row 10: Done
        this.addRenderableWidget(Button.builder(
            Component.literal("完成"),
            b -> this.onClose()
        ).bounds(cx - 50, y, 100, 20).build());
    }

    @Override
    public void render(GuiGraphics guiGraphics, int mouseX, int mouseY, float partialTick) {
        int cx = this.width / 2;
        guiGraphics.drawCenteredString(this.font, this.title, cx, 20, 0xFFFFFF);

        int helpY = this.height / 2 + 75;
        guiGraphics.drawCenteredString(this.font,
            "§d走位§7→§6击飞§7→§e补黑曜§7→§b放水晶§7→§c打破 | §5重生锚§7自动攻击",
            cx, helpY, 0xFFFFFF);
        guiGraphics.drawCenteredString(this.font,
            "§7走位模式: §c关§7/§a瞬移§7(setPos)/§5珍珠§7(末影珍珠,不易被检测)",
            cx, helpY + 12, 0xFFFFFF);
        guiGraphics.drawCenteredString(this.font,
            "§7重生锚: 放黑曜石盾→放锚→荧石充能→引爆 | 优先KB1剑",
            cx, helpY + 24, 0xFFFFFF);
        guiGraphics.drawCenteredString(this.font,
            "§a防御§7: 检测危险水晶/锚→黑曜石挡→瞬移躲避 | §7站同层自伤极低",
            cx, helpY + 36, 0xFFFFFF);
        guiGraphics.drawCenteredString(this.font,
            "§c快捷栏: 剑+水晶+黑曜石+§5珍珠§c+§5锚+荧石 §6| 补图腾独立运行",
            cx, helpY + 48, 0xFFFFFF);
        guiGraphics.drawCenteredString(this.font,
            "§d;离谱CPVP§7: BlinkCrystal / AnchorRush / ChaosCycle / DashCA(40格,10格dash)",
            cx, helpY + 60, 0xFFFFFF);

        super.render(guiGraphics, mouseX, mouseY, partialTick);
    }

    @Override
    public void onClose() {
        if (this.minecraft != null) this.minecraft.setScreen(parent);
    }

    @Override
    public boolean isPauseScreen() { return false; }
}
