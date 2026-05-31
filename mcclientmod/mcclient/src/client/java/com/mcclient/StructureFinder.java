package com.mcclient;

import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.core.BlockPos;
import net.minecraft.network.chat.Component;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.chunk.LevelChunk;
import net.minecraft.world.level.chunk.LevelChunkSection;
import net.minecraft.world.level.chunk.status.ChunkStatus;

import java.util.*;

public class StructureFinder {
    private static StructureFinder instance;

    public enum StructureType {
        TRIAL_CHAMBERS("试炼密室", () -> new Block[]{ Blocks.TRIAL_SPAWNER, Blocks.VAULT }),
        STRONGHOLD("要塞", () -> new Block[]{ Blocks.END_PORTAL_FRAME }),
        OCEAN_MONUMENT("海底神殿", () -> new Block[]{ Blocks.WET_SPONGE }),
        NETHER_FORTRESS("下界要塞", () -> new Block[]{ Blocks.NETHER_BRICK_FENCE }),
        BASTION_REMNANT("堡垒遗迹", () -> new Block[]{ Blocks.GILDED_BLACKSTONE }),
        END_CITY("末地城", () -> new Block[]{ Blocks.END_ROD, Blocks.PURPUR_PILLAR }),
        ANCIENT_CITY("远古城市", () -> new Block[]{ Blocks.SCULK_SHRIEKER, Blocks.SCULK_CATALYST }),
        TRAIL_RUINS("古迹废墟", () -> new Block[]{ Blocks.SUSPICIOUS_GRAVEL }),
        DESERT_PYRAMID("沙漠神殿", () -> new Block[]{ Blocks.TNT, Blocks.SUSPICIOUS_SAND }),
        JUNGLE_TEMPLE("丛林神庙", () -> new Block[]{ Blocks.DISPENSER, Blocks.TRIPWIRE_HOOK }),
        SWAMP_HUT("沼泽小屋", () -> new Block[]{ Blocks.CAULDRON }),
        IGLOO("雪屋", () -> new Block[]{ Blocks.BREWING_STAND }),
        SHIPWRECK("沉船", () -> new Block[]{ Blocks.CHEST });

        public final String displayName;
        private final java.util.function.Supplier<Block[]> blockSupplier;
        private Block[] cachedBlocks;

        StructureType(String displayName, java.util.function.Supplier<Block[]> blockSupplier) {
            this.displayName = displayName;
            this.blockSupplier = blockSupplier;
        }

        public Block[] getSignatureBlocks() {
            if (cachedBlocks == null) cachedBlocks = blockSupplier.get();
            return cachedBlocks;
        }
    }

    private boolean enabled = false;
    private StructureType selectedType = StructureType.TRIAL_CHAMBERS;
    private final List<BlockPos> structureLocations = new ArrayList<>();
    private int scanCooldown = 0;
    private boolean scanning = false;
    private int autoScanSeconds = 5;
    private boolean notifyOnFound = true;
    private int previousFoundCount = 0;

    private List<long[]> pendingChunks = null;
    private int pendingIndex = 0;
    private List<BlockPos> pendingResults = null;
    private static final int CHUNKS_PER_TICK = 64;

    public static StructureFinder getInstance() {
        if (instance == null) instance = new StructureFinder();
        return instance;
    }

    public void tick() {
        if (!enabled) return;

        if (scanning && pendingChunks != null) {
            tickIncrementalScan();
            return;
        }

        if (--scanCooldown <= 0) {
            startScan();
            scanCooldown = autoScanSeconds * 20;
        }
    }

    private void startScan() {
        Minecraft mc = Minecraft.getInstance();
        if (mc.player == null || mc.level == null) return;

        BlockPos playerPos = mc.player.blockPosition();
        int renderDist = mc.options.getEffectiveRenderDistance();
        int pcx = playerPos.getX() >> 4;
        int pcz = playerPos.getZ() >> 4;

        pendingChunks = new ArrayList<>();
        for (int cx = pcx - renderDist; cx <= pcx + renderDist; cx++) {
            for (int cz = pcz - renderDist; cz <= pcz + renderDist; cz++) {
                pendingChunks.add(new long[]{ cx, cz });
            }
        }
        pendingIndex = 0;
        pendingResults = new ArrayList<>();
        previousFoundCount = structureLocations.size();
        scanning = true;
    }

    private void tickIncrementalScan() {
        Minecraft mc = Minecraft.getInstance();
        if (mc.player == null || mc.level == null) {
            cancelScan();
            return;
        }

        ClientLevel level = mc.level;
        Block[] targets = selectedType.getSignatureBlocks();
        Set<Block> targetSet = new HashSet<>(Arrays.asList(targets));
        int minBuildY = level.getMinY();
        int sectionsPerChunk = level.getSectionsCount();

        int end = Math.min(pendingIndex + CHUNKS_PER_TICK, pendingChunks.size());
        for (int i = pendingIndex; i < end; i++) {
            long[] coords = pendingChunks.get(i);
            int cx = (int) coords[0];
            int cz = (int) coords[1];

            LevelChunk chunk = (LevelChunk) level.getChunkSource()
                .getChunk(cx, cz, ChunkStatus.FULL, false);
            if (chunk == null) continue;

            LevelChunkSection[] sections = chunk.getSections();
            for (int si = 0; si < sections.length && si < sectionsPerChunk; si++) {
                LevelChunkSection section = sections[si];
                if (section == null || section.hasOnlyAir()) continue;

                boolean hasPaletteMatch = false;
                for (Block target : targets) {
                    Block t = target;
                    if (section.maybeHas(state -> state.is(t))) {
                        hasPaletteMatch = true;
                        break;
                    }
                }
                if (!hasPaletteMatch) continue;

                int baseY = minBuildY + si * 16;
                for (int x = 0; x < 16; x++) {
                    for (int y = 0; y < 16; y++) {
                        for (int z = 0; z < 16; z++) {
                            if (targetSet.contains(section.getBlockState(x, y, z).getBlock())) {
                                pendingResults.add(new BlockPos(cx * 16 + x, baseY + y, cz * 16 + z));
                            }
                        }
                    }
                }
            }
        }
        pendingIndex = end;

        if (pendingIndex >= pendingChunks.size()) {
            finishScan(mc.player.blockPosition());
        }
    }

    private void finishScan(BlockPos playerPos) {
        structureLocations.clear();
        structureLocations.addAll(clusterLocations(pendingResults));
        structureLocations.sort(Comparator.comparingDouble(pos -> pos.distSqr(playerPos)));

        int newCount = structureLocations.size();
        if (notifyOnFound && newCount > 0 && newCount != previousFoundCount) {
            sendNotification(playerPos);
        }

        cancelScan();
    }

    private void sendNotification(BlockPos playerPos) {
        Minecraft mc = Minecraft.getInstance();
        if (mc.player == null) return;

        BlockPos nearest = structureLocations.get(0);
        double dist = Math.sqrt(playerPos.distSqr(nearest));
        String msg = String.format("§6[结构寻找] §a发现 %d 处 %s§7！最近: §e(%d, %d, %d) §7距离 §e%.0f §7格",
            structureLocations.size(), selectedType.displayName,
            nearest.getX(), nearest.getY(), nearest.getZ(), dist);
        mc.player.displayClientMessage(Component.literal(msg), false);
    }

    private void cancelScan() {
        scanning = false;
        pendingChunks = null;
        pendingResults = null;
        pendingIndex = 0;
    }

    public void scan() {
        Minecraft mc = Minecraft.getInstance();
        if (mc.player == null || mc.level == null) return;

        ClientLevel level = mc.level;
        BlockPos playerPos = mc.player.blockPosition();
        int renderDist = mc.options.getEffectiveRenderDistance();
        int pcx = playerPos.getX() >> 4;
        int pcz = playerPos.getZ() >> 4;

        Block[] targets = selectedType.getSignatureBlocks();
        Set<Block> targetSet = new HashSet<>(Arrays.asList(targets));

        List<BlockPos> rawFound = new ArrayList<>();
        int minBuildY = level.getMinY();
        int sectionsPerChunk = level.getSectionsCount();

        for (int cx = pcx - renderDist; cx <= pcx + renderDist; cx++) {
            for (int cz = pcz - renderDist; cz <= pcz + renderDist; cz++) {
                LevelChunk chunk = (LevelChunk) level.getChunkSource()
                    .getChunk(cx, cz, ChunkStatus.FULL, false);
                if (chunk == null) continue;

                LevelChunkSection[] sections = chunk.getSections();
                for (int si = 0; si < sections.length && si < sectionsPerChunk; si++) {
                    LevelChunkSection section = sections[si];
                    if (section == null || section.hasOnlyAir()) continue;

                    boolean hasPaletteMatch = false;
                    for (Block target : targets) {
                        Block t = target;
                        if (section.maybeHas(state -> state.is(t))) {
                            hasPaletteMatch = true;
                            break;
                        }
                    }
                    if (!hasPaletteMatch) continue;

                    int baseY = minBuildY + si * 16;
                    for (int x = 0; x < 16; x++) {
                        for (int y = 0; y < 16; y++) {
                            for (int z = 0; z < 16; z++) {
                                if (targetSet.contains(section.getBlockState(x, y, z).getBlock())) {
                                    rawFound.add(new BlockPos(cx * 16 + x, baseY + y, cz * 16 + z));
                                }
                            }
                        }
                    }
                }
            }
        }

        int oldCount = structureLocations.size();
        structureLocations.clear();
        structureLocations.addAll(clusterLocations(rawFound));
        structureLocations.sort(Comparator.comparingDouble(pos -> pos.distSqr(playerPos)));

        if (notifyOnFound && !structureLocations.isEmpty() && structureLocations.size() != oldCount) {
            sendNotification(playerPos);
        }
        scanning = false;
    }

    private List<BlockPos> clusterLocations(List<BlockPos> raw) {
        if (raw.isEmpty()) return Collections.emptyList();

        Map<Long, List<BlockPos>> cells = new HashMap<>();
        for (BlockPos pos : raw) {
            int cellX = Math.floorDiv(pos.getX(), 48);
            int cellZ = Math.floorDiv(pos.getZ(), 48);
            long key = ((long) cellX << 32) | (cellZ & 0xFFFFFFFFL);
            cells.computeIfAbsent(key, k -> new ArrayList<>()).add(pos);
        }

        List<BlockPos> result = new ArrayList<>();
        for (List<BlockPos> cell : cells.values()) {
            double avgX = 0, avgY = 0, avgZ = 0;
            for (BlockPos p : cell) {
                avgX += p.getX();
                avgY += p.getY();
                avgZ += p.getZ();
            }
            int n = cell.size();
            result.add(new BlockPos((int)(avgX / n), (int)(avgY / n), (int)(avgZ / n)));
        }
        return result;
    }

    public boolean isEnabled() { return enabled; }

    public void setEnabled(boolean enabled) {
        this.enabled = enabled;
        if (enabled) {
            scanCooldown = 0;
            previousFoundCount = 0;
        } else {
            structureLocations.clear();
            cancelScan();
        }
    }

    public void toggleEnabled() {
        setEnabled(!enabled);
    }

    public StructureType getSelectedType() { return selectedType; }

    public void setSelectedType(StructureType type) {
        this.selectedType = type;
        if (enabled) {
            structureLocations.clear();
            cancelScan();
            scanCooldown = 0;
            previousFoundCount = 0;
        }
    }

    public void cycleType() {
        StructureType[] types = StructureType.values();
        int next = (selectedType.ordinal() + 1) % types.length;
        setSelectedType(types[next]);
    }

    public int getAutoScanSeconds() { return autoScanSeconds; }
    public void setAutoScanSeconds(int seconds) {
        this.autoScanSeconds = Math.max(1, Math.min(60, seconds));
    }

    public boolean isNotifyOnFound() { return notifyOnFound; }
    public void toggleNotify() { notifyOnFound = !notifyOnFound; }

    public List<BlockPos> getFoundLocations() {
        return Collections.unmodifiableList(structureLocations);
    }

    public BlockPos getNearestLocation() {
        return structureLocations.isEmpty() ? null : structureLocations.get(0);
    }

    public String getFormattedStatus() {
        if (!enabled) return "§c关闭";
        if (scanning) return selectedType.displayName + " §e扫描中...";
        if (structureLocations.isEmpty()) return selectedType.displayName + " §7未找到";
        BlockPos nearest = structureLocations.get(0);
        Minecraft mc = Minecraft.getInstance();
        double dist = mc.player != null
            ? Math.sqrt(mc.player.blockPosition().distSqr(nearest))
            : 0;
        return String.format("%s §a%d处 §7最近(%d,%d,%d) §e%.0f格",
            selectedType.displayName, structureLocations.size(),
            nearest.getX(), nearest.getY(), nearest.getZ(), dist);
    }
}
