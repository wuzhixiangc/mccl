package com.mcclient.gui;

import com.mcclient.BlockFinderManager;
import com.mcclient.BoatNavigationManager;
import com.mcclient.ChunkVersionDetector;
import com.mcclient.ElytraSwapManager;
import com.mcclient.OptionsManager;
import com.mcclient.PlayerFinderManager;
import com.mcclient.SeedCracker;
import com.mcclient.SocraticManager;
import com.mcclient.StructureFinder;
import net.minecraft.client.gui.GuiGraphics;
import net.minecraft.client.gui.components.AbstractSliderButton;
import net.minecraft.client.gui.components.Button;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.network.chat.Component;

public class OptionsScreen extends Screen {
    private final Screen parent;
    private final OptionsManager optionsManager;
    private final StructureFinder structureFinder;
    private final SeedCracker seedCracker;
    private final ElytraSwapManager elytraSwap;
    private final BlockFinderManager blockFinder;
    private final BoatNavigationManager boatNav;
    private final PlayerFinderManager playerFinder;
    private final ChunkVersionDetector chunkVersion;
    private final SocraticManager socratic;

    private Button structureToggleButton;
    private Button seedCrackToggleButton;
    private Button seedCrackStartButton;

    private static final int SCAN_MIN = 1;
    private static final int SCAN_MAX = 60;

    private static final int BTN_H = 14;
    private static final int ROW_H = 16;

    public OptionsScreen(Screen parent) {
        super(Component.literal("其他选项"));
        this.parent = parent;
        this.optionsManager = OptionsManager.getInstance();
        this.structureFinder = StructureFinder.getInstance();
        this.seedCracker = SeedCracker.getInstance();
        this.elytraSwap = ElytraSwapManager.getInstance();
        this.blockFinder = BlockFinderManager.getInstance();
        this.boatNav = BoatNavigationManager.getInstance();
        this.playerFinder = PlayerFinderManager.getInstance();
        this.chunkVersion = ChunkVersionDetector.getInstance();
        this.socratic = SocraticManager.getInstance();
    }

    @Override
    protected void init() {
        super.init();

        int cx = this.width / 2;
        int startY = 22;
        int row = 0;
        int w = 300;
        int halfW = w / 2 - 2;

        // Row 0: Fullbright + Lock FOV + Block finder + Player finder + Chunk ver (5 buttons)
        int fw = w / 5 - 1;
        this.addRenderableWidget(Button.builder(
            Component.literal(optionsManager.isFullbright() ? "全亮:§a开" : "全亮:§c关"),
            button -> {
                optionsManager.toggleFullbright();
                button.setMessage(Component.literal(
                    optionsManager.isFullbright() ? "全亮:§a开" : "全亮:§c关"));
            }
        ).bounds(cx - 150, startY + row * ROW_H, fw, BTN_H).build());

        this.addRenderableWidget(Button.builder(
            Component.literal(optionsManager.isNoFovEffect() ? "锁FOV:§a开" : "锁FOV:§c关"),
            button -> {
                optionsManager.toggleNoFovEffect();
                button.setMessage(Component.literal(
                    optionsManager.isNoFovEffect() ? "锁FOV:§a开" : "锁FOV:§c关"));
            }
        ).bounds(cx - 150 + (fw + 1), startY + row * ROW_H, fw, BTN_H).build());

        this.addRenderableWidget(Button.builder(
            Component.literal(blockFinder.isEnabled() ? "方块:§a开" : "方块:§c关"),
            button -> {
                blockFinder.toggleEnabled();
                button.setMessage(Component.literal(
                    blockFinder.isEnabled() ? "方块:§a开" : "方块:§c关"));
            }
        ).bounds(cx - 150 + (fw + 1) * 2, startY + row * ROW_H, fw, BTN_H).build());

        this.addRenderableWidget(Button.builder(
            Component.literal(playerFinder.isEnabled() ? "玩家:§a开" : "玩家:§c关"),
            button -> {
                playerFinder.toggleEnabled();
                button.setMessage(Component.literal(
                    playerFinder.isEnabled() ? "玩家:§a开" : "玩家:§c关"));
            }
        ).bounds(cx - 150 + (fw + 1) * 3, startY + row * ROW_H, fw, BTN_H).build());

        this.addRenderableWidget(Button.builder(
            Component.literal(chunkVersion.isEnabled() ? "区块:§a开" : "区块:§c关"),
            button -> {
                chunkVersion.toggleEnabled();
                button.setMessage(Component.literal(
                    chunkVersion.isEnabled() ? "区块:§a开" : "区块:§c关"));
            }
        ).bounds(cx - 150 + (fw + 1) * 4, startY + row * ROW_H, fw + 4, BTN_H).build());
        row++;

        // Row 1: Elytra swap + Boat nav + Socratic (3 buttons)
        int thirdW = w / 3 - 1;
        this.addRenderableWidget(Button.builder(
            Component.literal(elytraSwap.isEnabled() ? "鞘翅切换: §a开" : "鞘翅切换: §c关"),
            button -> {
                elytraSwap.toggleEnabled();
                button.setMessage(Component.literal(
                    elytraSwap.isEnabled() ? "鞘翅切换: §a开" : "鞘翅切换: §c关"));
            }
        ).bounds(cx - 150, startY + row * ROW_H, thirdW, BTN_H).build());

        this.addRenderableWidget(Button.builder(
            Component.literal(boatNav.isEnabled() ? "自动船: §a开" : "自动船: §c关"),
            button -> {
                boatNav.toggleEnabled();
                button.setMessage(Component.literal(
                    boatNav.isEnabled() ? "自动船: §a开" : "自动船: §c关"));
            }
        ).bounds(cx - 150 + thirdW + 1, startY + row * ROW_H, thirdW, BTN_H).build());

        this.addRenderableWidget(Button.builder(
            Component.literal(socratic.isEnabled() ? "苏格拉底: §a开" : "苏格拉底: §c关"),
            button -> {
                socratic.toggleEnabled();
                button.setMessage(Component.literal(
                    socratic.isEnabled() ? "苏格拉底: §a开" : "苏格拉底: §c关"));
            }
        ).bounds(cx - 150 + (thirdW + 1) * 2, startY + row * ROW_H, thirdW + 2, BTN_H).build());
        row++;

        // Row 2: Elytra sub-options (3 buttons)
        this.addRenderableWidget(Button.builder(
            Component.literal(elytraSwap.isAutoSwap() ? "落地切换: §a开" : "落地切换: §c关"),
            button -> {
                elytraSwap.toggleAutoSwap();
                button.setMessage(Component.literal(
                    elytraSwap.isAutoSwap() ? "落地切换: §a开" : "落地切换: §c关"));
            }
        ).bounds(cx - 150, startY + row * ROW_H, thirdW, BTN_H).build());

        this.addRenderableWidget(Button.builder(
            Component.literal(elytraSwap.isBoostSwap() ? "省耐久: §a开" : "省耐久: §c关"),
            button -> {
                elytraSwap.toggleBoostSwap();
                button.setMessage(Component.literal(
                    elytraSwap.isBoostSwap() ? "省耐久: §a开" : "省耐久: §c关"));
            }
        ).bounds(cx - 150 + thirdW + 1, startY + row * ROW_H, thirdW, BTN_H).build());

        this.addRenderableWidget(Button.builder(
            Component.literal("手动切换"),
            button -> elytraSwap.manualSwap()
        ).bounds(cx - 150 + (thirdW + 1) * 2, startY + row * ROW_H, thirdW + 2, BTN_H).build());
        row++;

        // Row 3: Structure type
        this.addRenderableWidget(Button.builder(
            Component.literal("结构类型: " + structureFinder.getSelectedType().displayName),
            button -> {
                structureFinder.cycleType();
                button.setMessage(Component.literal(
                    "结构类型: " + structureFinder.getSelectedType().displayName));
            }
        ).bounds(cx - 150, startY + row * ROW_H, w, BTN_H).build());
        row++;

        // Row 4: Structure finder toggle
        structureToggleButton = Button.builder(
            Component.literal(structureFinder.isEnabled()
                ? "结构寻找: §a开" : "结构寻找: §c关"),
            button -> {
                structureFinder.toggleEnabled();
                button.setMessage(Component.literal(
                    structureFinder.isEnabled()
                        ? "结构寻找: §a开" : "结构寻找: §c关"));
            }
        ).bounds(cx - 150, startY + row * ROW_H, halfW, BTN_H).build();
        this.addRenderableWidget(structureToggleButton);

        this.addRenderableWidget(Button.builder(
            Component.literal(structureFinder.isNotifyOnFound()
                ? "发现提示: §a开" : "发现提示: §c关"),
            button -> {
                structureFinder.toggleNotify();
                button.setMessage(Component.literal(
                    structureFinder.isNotifyOnFound()
                        ? "发现提示: §a开" : "发现提示: §c关"));
            }
        ).bounds(cx - 150 + halfW + 4, startY + row * ROW_H, halfW, BTN_H).build());
        row++;

        // Row 5: Auto-scan slider
        double sliderVal = (double)(structureFinder.getAutoScanSeconds() - SCAN_MIN) / (SCAN_MAX - SCAN_MIN);
        this.addRenderableWidget(new AbstractSliderButton(
            cx - 150, startY + row * ROW_H, w, BTN_H,
            Component.literal("扫描间隔: " + structureFinder.getAutoScanSeconds() + "秒"),
            sliderVal
        ) {
            @Override
            protected void updateMessage() {
                int val = (int)(this.value * (SCAN_MAX - SCAN_MIN) + SCAN_MIN);
                structureFinder.setAutoScanSeconds(val);
                this.setMessage(Component.literal("扫描间隔: " + val + "秒"));
            }
            @Override
            protected void applyValue() {
                int val = (int)(this.value * (SCAN_MAX - SCAN_MIN) + SCAN_MIN);
                structureFinder.setAutoScanSeconds(val);
            }
        });
        row++;

        // Row 6: Scan now
        this.addRenderableWidget(Button.builder(
            Component.literal("立即扫描"),
            button -> {
                if (!structureFinder.isEnabled()) {
                    structureFinder.setEnabled(true);
                    structureToggleButton.setMessage(Component.literal("结构寻找: §a开"));
                }
                structureFinder.scan();
            }
        ).bounds(cx - 150, startY + row * ROW_H, w, BTN_H).build());
        row++;

        // Row 7: Seed cracker toggle
        seedCrackToggleButton = Button.builder(
            Component.literal(seedCracker.isEnabled()
                ? "种子破解: §a开" : "种子破解: §c关"),
            button -> {
                seedCracker.toggleEnabled();
                button.setMessage(Component.literal(
                    seedCracker.isEnabled()
                        ? "种子破解: §a开" : "种子破解: §c关"));
            }
        ).bounds(cx - 150, startY + row * ROW_H, w, BTN_H).build();
        this.addRenderableWidget(seedCrackToggleButton);
        row++;

        // Row 8: Start cracking
        seedCrackStartButton = Button.builder(
            Component.literal(getSeedCrackStartLabel()),
            button -> {
                if (seedCracker.getState() == SeedCracker.State.CRACKING) return;
                if (!seedCracker.isEnabled()) {
                    seedCracker.setEnabled(true);
                    seedCrackToggleButton.setMessage(Component.literal("种子破解: §a开"));
                }
                seedCracker.startCracking();
                button.setMessage(Component.literal(getSeedCrackStartLabel()));
            }
        ).bounds(cx - 150, startY + row * ROW_H, w, BTN_H).build();
        this.addRenderableWidget(seedCrackStartButton);
        row++;

        // Row 9: Clear crack data
        this.addRenderableWidget(Button.builder(
            Component.literal("清除破解数据"),
            button -> {
                seedCracker.clearData();
                seedCrackStartButton.setMessage(Component.literal(getSeedCrackStartLabel()));
            }
        ).bounds(cx - 150, startY + row * ROW_H, w, BTN_H).build());
        row++;

        // Row 10: Back
        this.addRenderableWidget(Button.builder(
            Component.literal("返回"),
            button -> this.minecraft.setScreen(this.parent)
        ).bounds(cx - 150, startY + row * ROW_H, w, BTN_H).build());
    }

    private String getSeedCrackStartLabel() {
        double bits = seedCracker.getBitsCollected();
        if (seedCracker.getState() == SeedCracker.State.CRACKING) {
            return String.format("破解中... %d%%", seedCracker.getProgressPercent());
        }
        if (bits < 32) {
            return String.format("开始破解 (需更多数据: %.1f/40 bits)", bits);
        }
        return String.format("开始破解 (%.1f bits, %d结构)", bits, seedCracker.getStructureCount());
    }

    @Override
    public void render(GuiGraphics guiGraphics, int mouseX, int mouseY, float partialTick) {
        super.render(guiGraphics, mouseX, mouseY, partialTick);
        guiGraphics.drawCenteredString(this.font, this.title, this.width / 2, 10, 0xFFFFFF);

        int infoY = this.height - 40;

        if (structureFinder.isEnabled() && !structureFinder.getFoundLocations().isEmpty()) {
            String info = String.format("§a找到 %d 处 %s",
                structureFinder.getFoundLocations().size(),
                structureFinder.getSelectedType().displayName);
            guiGraphics.drawCenteredString(this.font, info, this.width / 2, infoY, 0xFFFFFF);
            infoY += 12;
        }

        if (seedCracker.isEnabled()) {
            String seedInfo = "§7种子: " + seedCracker.getFormattedStatus();
            guiGraphics.drawCenteredString(this.font, seedInfo, this.width / 2, infoY, 0xFFFFFF);
            infoY += 12;

            if (seedCracker.isHashedSeedCaptured()) {
                guiGraphics.drawCenteredString(this.font, "§7哈希种子: §a已捕获", this.width / 2, infoY, 0xFFFFFF);
            } else {
                guiGraphics.drawCenteredString(this.font, "§7哈希种子: §c未捕获 (进入世界后自动获取)", this.width / 2, infoY, 0xFFFFFF);
            }
        }

        if (seedCrackStartButton != null && seedCracker.getState() == SeedCracker.State.CRACKING) {
            seedCrackStartButton.setMessage(Component.literal(getSeedCrackStartLabel()));
        }
    }
}
