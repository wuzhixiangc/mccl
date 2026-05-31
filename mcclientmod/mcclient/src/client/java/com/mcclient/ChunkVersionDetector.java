package com.mcclient;

import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.chunk.LevelChunk;
import net.minecraft.world.level.chunk.status.ChunkStatus;

import java.util.HashMap;
import java.util.Map;

public class ChunkVersionDetector {
    private static ChunkVersionDetector instance;

    private boolean enabled = false;
    private final Map<Long, String> cache = new HashMap<>();
    private int lastChunkX = Integer.MIN_VALUE, lastChunkZ = Integer.MIN_VALUE;
    private String currentVersion = "---";
    private int scanCounter = 0;
    private static final int SCAN_INTERVAL = 20;

    private ChunkVersionDetector() {}

    public static ChunkVersionDetector getInstance() {
        if (instance == null) instance = new ChunkVersionDetector();
        return instance;
    }

    public void tick() {
        if (!enabled) return;
        Minecraft mc = Minecraft.getInstance();
        if (mc.player == null || mc.level == null) return;

        int cx = mc.player.getBlockX() >> 4;
        int cz = mc.player.getBlockZ() >> 4;

        if (cx == lastChunkX && cz == lastChunkZ) return;
        lastChunkX = cx;
        lastChunkZ = cz;

        long key = ((long) cx << 32) | (cz & 0xFFFFFFFFL);
        String cached = cache.get(key);
        if (cached != null) {
            currentVersion = cached;
            return;
        }

        String version = detectVersion(mc.level, cx, cz);
        cache.put(key, version);
        currentVersion = version;

        if (cache.size() > 512) cache.clear();
    }

    private String detectVersion(ClientLevel level, int cx, int cz) {
        LevelChunk chunk = level.getChunkSource().getChunk(cx, cz, ChunkStatus.FULL, false);
        if (chunk == null) return "未加载";

        int baseX = cx << 4;
        int baseZ = cz << 4;

        boolean hasDeepslate = false;
        boolean hasTuff = false;
        boolean hasDripstone = false;
        boolean hasSculk = false;
        boolean hasMud = false;
        boolean hasCherryLeaves = false;
        boolean hasCopper = false;
        boolean hasAmethyst = false;
        boolean hasCoral = false;
        boolean hasBamboo = false;
        boolean hasSweetBerry = false;
        boolean hasLantern = false;
        boolean hasDeepContent = false;
        boolean hasBarrel = false;
        boolean hasSmoothBasalt = false;

        for (int sx = 0; sx < 16; sx += 2) {
            for (int sz = 0; sz < 16; sz += 2) {
                int x = baseX + sx;
                int z = baseZ + sz;

                for (int y = -64; y < 0; y += 3) {
                    BlockState state = chunk.getBlockState(new BlockPos(x, y, z));
                    Block b = state.getBlock();
                    if (!state.isAir() && b != Blocks.BEDROCK && b != Blocks.STONE
                            && b != Blocks.WATER && b != Blocks.LAVA) {
                        hasDeepContent = true;
                    }
                    if (b == Blocks.DEEPSLATE || b == Blocks.COBBLED_DEEPSLATE
                            || b == Blocks.DEEPSLATE_COAL_ORE || b == Blocks.DEEPSLATE_IRON_ORE
                            || b == Blocks.DEEPSLATE_GOLD_ORE || b == Blocks.DEEPSLATE_DIAMOND_ORE
                            || b == Blocks.DEEPSLATE_LAPIS_ORE || b == Blocks.DEEPSLATE_REDSTONE_ORE
                            || b == Blocks.DEEPSLATE_EMERALD_ORE || b == Blocks.DEEPSLATE_COPPER_ORE)
                        hasDeepslate = true;
                    if (b == Blocks.TUFF) hasTuff = true;
                    if (b == Blocks.SMOOTH_BASALT) hasSmoothBasalt = true;
                    if (b == Blocks.DRIPSTONE_BLOCK || b == Blocks.POINTED_DRIPSTONE) hasDripstone = true;
                    if (b == Blocks.SCULK || b == Blocks.SCULK_CATALYST
                            || b == Blocks.SCULK_SENSOR || b == Blocks.SCULK_SHRIEKER
                            || b == Blocks.SCULK_VEIN) hasSculk = true;
                }

                for (int y = 0; y < 128; y += 4) {
                    BlockState state = chunk.getBlockState(new BlockPos(x, y, z));
                    Block b = state.getBlock();
                    if (b == Blocks.COPPER_ORE || b == Blocks.RAW_COPPER_BLOCK) hasCopper = true;
                    if (b == Blocks.AMETHYST_BLOCK || b == Blocks.BUDDING_AMETHYST) hasAmethyst = true;
                    if (b == Blocks.MUD || b == Blocks.MUDDY_MANGROVE_ROOTS
                            || b == Blocks.MANGROVE_ROOTS) hasMud = true;
                    if (b == Blocks.CHERRY_LEAVES || b == Blocks.CHERRY_LOG) hasCherryLeaves = true;
                }

                for (int y = 32; y < 72; y += 2) {
                    BlockState state = chunk.getBlockState(new BlockPos(x, y, z));
                    Block b = state.getBlock();
                    if (b == Blocks.BRAIN_CORAL_BLOCK || b == Blocks.TUBE_CORAL_BLOCK
                            || b == Blocks.FIRE_CORAL_BLOCK || b == Blocks.HORN_CORAL_BLOCK
                            || b == Blocks.BUBBLE_CORAL_BLOCK || b == Blocks.KELP
                            || b == Blocks.KELP_PLANT || b == Blocks.SEA_PICKLE)
                        hasCoral = true;
                }
            }
        }

        if (hasSculk) return "§a1.19+";
        if (hasMud) return "§a1.19+";
        if (hasCherryLeaves) return "§a1.20+";
        if (hasDeepslate || hasTuff || hasSmoothBasalt || hasDripstone) return "§a1.18+";
        if (hasDeepContent) return "§e1.18+ §7(填充)";
        if (hasCopper || hasAmethyst) return "§e1.17+";
        if (hasCoral) return "§e1.13+";
        return "§c旧版";
    }

    public boolean isEnabled() { return enabled; }

    public void toggleEnabled() {
        enabled = !enabled;
        if (!enabled) {
            cache.clear();
            currentVersion = "---";
        }
    }

    public void setEnabled(boolean e) {
        if (this.enabled == e) return;
        this.enabled = e;
        if (!e) {
            cache.clear();
            currentVersion = "---";
        }
    }

    public String getFormattedStatus() {
        if (!enabled) return "§c关闭";
        return currentVersion + String.format(" §7[%d,%d]", lastChunkX, lastChunkZ);
    }
}
