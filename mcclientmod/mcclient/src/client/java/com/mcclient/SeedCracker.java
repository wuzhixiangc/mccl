package com.mcclient;

import com.mcclient.mixin.client.HashedSeedAccessor;
import net.minecraft.client.Minecraft;
import net.minecraft.core.BlockPos;
import net.minecraft.network.chat.Component;
import net.minecraft.world.level.biome.BiomeManager;

import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.security.MessageDigest;
import java.util.*;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;

public class SeedCracker {
    private static SeedCracker instance;

    public enum CrackableStructure {
        DESERT_PYRAMID("沙漠神殿", 14357617, 32, 8),
        JUNGLE_TEMPLE("丛林神庙", 14357619, 32, 8),
        SWAMP_HUT("沼泽小屋", 14357620, 32, 8),
        IGLOO("雪屋", 14357618, 32, 8),
        SHIPWRECK("沉船", 165745295, 24, 4);

        public final String displayName;
        public final int salt;
        public final int spacing;
        public final int separation;

        CrackableStructure(String displayName, int salt, int spacing, int separation) {
            this.displayName = displayName;
            this.salt = salt;
            this.spacing = spacing;
            this.separation = separation;
        }

        public int getOffset() {
            return spacing - separation;
        }

        public double getBitsPerStructure() {
            return Math.log(getOffset()) / Math.log(2) * 2;
        }
    }

    public static class StructureData {
        public final CrackableStructure type;
        public final int chunkX, chunkZ;
        public final int regionX, regionZ;
        public final int offsetX, offsetZ;

        public StructureData(CrackableStructure type, int chunkX, int chunkZ) {
            this.type = type;
            this.chunkX = chunkX;
            this.chunkZ = chunkZ;
            this.regionX = Math.floorDiv(chunkX, type.spacing);
            this.regionZ = Math.floorDiv(chunkZ, type.spacing);
            this.offsetX = chunkX - regionX * type.spacing;
            this.offsetZ = chunkZ - regionZ * type.spacing;
        }

        public boolean isValid() {
            return offsetX >= 0 && offsetX < type.getOffset()
                && offsetZ >= 0 && offsetZ < type.getOffset();
        }

        @Override
        public boolean equals(Object o) {
            if (this == o) return true;
            if (!(o instanceof StructureData other)) return false;
            return type == other.type && regionX == other.regionX && regionZ == other.regionZ;
        }

        @Override
        public int hashCode() {
            return Objects.hash(type, regionX, regionZ);
        }
    }

    public enum State { IDLE, COLLECTING, CRACKING, FOUND, FAILED }

    private boolean enabled = false;
    private State state = State.IDLE;
    private final CopyOnWriteArrayList<StructureData> collectedData = new CopyOnWriteArrayList<>();
    private final AtomicReference<Long> foundWorldSeed = new AtomicReference<>(null);
    private final AtomicReference<Set<Long>> foundStructureSeeds = new AtomicReference<>(new HashSet<>());
    private final AtomicInteger progressPercent = new AtomicInteger(0);
    private volatile String progressDetail = "";
    private volatile Thread crackThread = null;
    private volatile Thread[] workerThreads = null;
    private long hashedSeed = 0;
    private boolean hashedSeedCaptured = false;
    private boolean hashedSeedAttempted = false;

    public static SeedCracker getInstance() {
        if (instance == null) instance = new SeedCracker();
        return instance;
    }

    public void tick() {
        if (!enabled) return;

        if (!hashedSeedCaptured) {
            captureHashedSeed();
        }

        if (state == State.COLLECTING || state == State.IDLE) {
            autoCollectFromStructureFinder();
        }
    }

    private void captureHashedSeed() {
        Minecraft mc = Minecraft.getInstance();
        if (mc.level == null) return;
        if (hashedSeedAttempted) return;
        try {
            BiomeManager bm = mc.level.getBiomeManager();
            hashedSeed = ((HashedSeedAccessor) bm).getBiomeZoomSeed();
            hashedSeedCaptured = true;
            hashedSeedAttempted = true;
        } catch (Exception ignored) {
        }
    }

    private void autoCollectFromStructureFinder() {
        StructureFinder finder = StructureFinder.getInstance();
        if (!finder.isEnabled()) return;

        StructureFinder.StructureType finderType = finder.getSelectedType();
        CrackableStructure crackType = mapFinderTypeToCrackable(finderType);
        if (crackType == null) return;

        boolean highFP = HIGH_FP_TYPES.contains(finderType);

        for (BlockPos pos : finder.getFoundLocations()) {
            int chunkX = pos.getX() >> 4;
            int chunkZ = pos.getZ() >> 4;
            StructureData data = new StructureData(crackType, chunkX, chunkZ);
            if (data.isValid() && !collectedData.contains(data)) {
                collectedData.add(data);
                if (state == State.IDLE) {
                    state = State.COLLECTING;
                }
                Minecraft mc = Minecraft.getInstance();
                if (mc.player != null) {
                    String fpWarn = highFP ? " §c(可能误报)" : "";
                    String msg = String.format("§6[种子破解] §a收集到 %s §7区块(%d,%d) §e%.1f/40 bits%s",
                        crackType.displayName, chunkX, chunkZ, getBitsCollected(), fpWarn);
                    mc.player.displayClientMessage(Component.literal(msg), false);
                }
            }
        }
    }

    private CrackableStructure mapFinderTypeToCrackable(StructureFinder.StructureType finderType) {
        return switch (finderType) {
            case DESERT_PYRAMID -> CrackableStructure.DESERT_PYRAMID;
            case JUNGLE_TEMPLE -> CrackableStructure.JUNGLE_TEMPLE;
            case SWAMP_HUT -> CrackableStructure.SWAMP_HUT;
            case IGLOO -> CrackableStructure.IGLOO;
            case SHIPWRECK -> CrackableStructure.SHIPWRECK;
            default -> null;
        };
    }

    private static final Set<StructureFinder.StructureType> HIGH_FP_TYPES = Set.of(
        StructureFinder.StructureType.SHIPWRECK,
        StructureFinder.StructureType.SWAMP_HUT
    );

    public double getBitsCollected() {
        double bits = 0;
        for (StructureData d : collectedData) {
            bits += d.type.getBitsPerStructure();
        }
        return bits;
    }

    public void addStructureManually(CrackableStructure type, int chunkX, int chunkZ) {
        StructureData data = new StructureData(type, chunkX, chunkZ);
        if (data.isValid() && !collectedData.contains(data)) {
            collectedData.add(data);
            if (state == State.IDLE) {
                state = State.COLLECTING;
            }
        }
    }

    public void startCracking() {
        if (state == State.CRACKING) return;
        if (getBitsCollected() < 32) return;

        state = State.CRACKING;
        progressPercent.set(0);
        progressDetail = "准备中...";
        foundWorldSeed.set(null);
        foundStructureSeeds.set(new HashSet<>());

        List<StructureData> snapshot = new ArrayList<>(collectedData);

        crackThread = new Thread(() -> {
            try {
                runLiftingAlgorithm(snapshot);
            } catch (Exception e) {
                progressDetail = "错误: " + e.getMessage();
                state = State.FAILED;
            }
        }, "SeedCracker-Worker");
        crackThread.setDaemon(true);
        crackThread.start();
    }

    private void runLiftingAlgorithm(List<StructureData> structures) {
        progressDetail = "阶段1: 筛选低19位...";

        List<Long> phase1Survivors = new ArrayList<>();
        long phase1Total = 1L << 19;

        for (long lowerBits = 0; lowerBits < phase1Total; lowerBits++) {
            if (Thread.currentThread().isInterrupted()) return;

            if ((lowerBits & 0xFFFF) == 0) {
                int pct = (int) (lowerBits * 30 / phase1Total);
                progressPercent.set(pct);
            }

            boolean match = true;
            for (StructureData data : structures) {
                long regionSeed = (long) data.regionX * 341873128712L
                    + (long) data.regionZ * 132897987541L
                    + lowerBits + data.type.salt;
                Random rand = new Random(regionSeed);
                int offX = rand.nextInt(data.type.getOffset());
                int offZ = rand.nextInt(data.type.getOffset());
                if (offX % 4 != data.offsetX % 4 || offZ % 4 != data.offsetZ % 4) {
                    match = false;
                    break;
                }
            }

            if (match) {
                phase1Survivors.add(lowerBits);
            }
        }

        progressPercent.set(30);
        progressDetail = String.format("阶段2: 扩展到48位 (%d个候选)...", phase1Survivors.size());

        if (phase1Survivors.isEmpty()) {
            progressDetail = "阶段1无候选 - 数据可能不准确";
            state = State.FAILED;
            return;
        }

        Set<Long> structureSeeds = Collections.synchronizedSet(new HashSet<>());

        int threadCount = Math.min(4, Runtime.getRuntime().availableProcessors());
        Thread[] workers = new Thread[threadCount];
        workerThreads = workers;

        long rangePerThread = (1L << 29) / threadCount;
        long totalProgressUnits = (long) phase1Survivors.size() * threadCount;
        AtomicInteger survivorsCompleted = new AtomicInteger(0);

        for (int t = 0; t < threadCount; t++) {
            final int threadId = t;
            final long start = threadId * rangePerThread;
            final long end = (threadId == threadCount - 1) ? (1L << 29) : (threadId + 1) * rangePerThread;

            workers[t] = new Thread(() -> {
                for (int si = 0; si < phase1Survivors.size(); si++) {
                    if (Thread.currentThread().isInterrupted()) return;
                    long lower = phase1Survivors.get(si);

                    for (long upper = start; upper < end; upper++) {
                        if (Thread.currentThread().isInterrupted()) return;

                        long candidate = (upper << 19) | lower;

                        boolean match = true;
                        for (StructureData data : structures) {
                            long regionSeed = (long) data.regionX * 341873128712L
                                + (long) data.regionZ * 132897987541L
                                + candidate + data.type.salt;
                            Random rand = new Random(regionSeed);
                            int offX = rand.nextInt(data.type.getOffset());
                            int offZ = rand.nextInt(data.type.getOffset());
                            if (offX != data.offsetX || offZ != data.offsetZ) {
                                match = false;
                                break;
                            }
                        }

                        if (match) {
                            structureSeeds.add(candidate);
                        }
                    }

                    int done = survivorsCompleted.incrementAndGet();
                    int pct = 30 + (int) ((long) done * 60 / Math.max(1, totalProgressUnits));
                    progressPercent.set(Math.min(90, pct));
                }
            }, "SeedCracker-Phase2-" + threadId);
            workers[t].setDaemon(true);
            workers[t].start();
        }

        for (Thread w : workers) {
            try { w.join(); } catch (InterruptedException e) {
                for (Thread wk : workers) {
                    if (wk != null && wk.isAlive()) wk.interrupt();
                }
                return;
            }
        }
        workerThreads = null;

        progressPercent.set(90);
        foundStructureSeeds.set(structureSeeds);

        if (structureSeeds.isEmpty()) {
            progressDetail = "未找到结构种子 - 数据可能不准确";
            state = State.FAILED;
            return;
        }

        progressDetail = String.format("阶段3: 恢复世界种子 (%d个结构种子)...", structureSeeds.size());

        if (hashedSeedCaptured) {
            for (long structureSeed : structureSeeds) {
                if (Thread.currentThread().isInterrupted()) return;

                for (long upperBits = 0; upperBits < (1L << 16); upperBits++) {
                    long worldSeed = (upperBits << 48) | structureSeed;
                    if (obfuscateSeed(worldSeed) == hashedSeed) {
                        foundWorldSeed.set(worldSeed);
                        progressPercent.set(100);
                        progressDetail = "成功!";
                        state = State.FOUND;
                        notifyResult(worldSeed);
                        return;
                    }
                }
            }
            progressDetail = "哈希验证失败 - 数据可能不准确";
            state = State.FAILED;
        } else {
            if (structureSeeds.size() == 1) {
                long structSeed = structureSeeds.iterator().next();
                foundWorldSeed.set(structSeed);
                progressPercent.set(100);
                progressDetail = "找到结构种子 (无哈希验证)";
                state = State.FOUND;
                notifyResult(structSeed);
            } else {
                progressDetail = String.format("找到 %d 个结构种子 (无哈希验证)", structureSeeds.size());
                state = State.FOUND;
                progressPercent.set(100);
            }
        }
    }

    private void notifyResult(long seed) {
        Minecraft mc = Minecraft.getInstance();
        if (mc.player != null) {
            mc.execute(() -> {
                String msg = String.format("§6[种子破解] §a成功! 种子: §e%d", seed);
                mc.player.displayClientMessage(Component.literal(msg), false);
            });
        }
    }

    static long obfuscateSeed(long seed) {
        try {
            MessageDigest md = MessageDigest.getInstance("SHA-256");
            byte[] input = ByteBuffer.allocate(8).order(ByteOrder.LITTLE_ENDIAN).putLong(seed).array();
            byte[] hash = md.digest(input);
            return ByteBuffer.wrap(hash).order(ByteOrder.LITTLE_ENDIAN).getLong();
        } catch (Exception e) {
            return 0;
        }
    }

    public boolean isEnabled() { return enabled; }

    public void setEnabled(boolean enabled) {
        this.enabled = enabled;
        if (!enabled) {
            stopCracking();
            state = State.IDLE;
        } else {
            if (state == State.IDLE && !collectedData.isEmpty()) {
                state = State.COLLECTING;
            }
        }
    }

    public void toggleEnabled() {
        setEnabled(!enabled);
    }

    public void clearData() {
        stopCracking();
        collectedData.clear();
        foundWorldSeed.set(null);
        foundStructureSeeds.set(new HashSet<>());
        hashedSeedCaptured = false;
        hashedSeedAttempted = false;
        hashedSeed = 0;
        progressPercent.set(0);
        progressDetail = "";
        state = State.IDLE;
    }

    private void stopCracking() {
        Thread[] wk = workerThreads;
        if (wk != null) {
            for (Thread t : wk) {
                if (t != null && t.isAlive()) t.interrupt();
            }
            workerThreads = null;
        }
        if (crackThread != null && crackThread.isAlive()) {
            crackThread.interrupt();
            crackThread = null;
        }
    }

    public State getState() { return state; }
    public int getProgressPercent() { return progressPercent.get(); }
    public int getStructureCount() { return collectedData.size(); }
    public List<StructureData> getCollectedData() { return Collections.unmodifiableList(collectedData); }
    public Long getFoundWorldSeed() { return foundWorldSeed.get(); }
    public Set<Long> getFoundStructureSeeds() { return foundStructureSeeds.get(); }
    public boolean isHashedSeedCaptured() { return hashedSeedCaptured; }

    public String getFormattedStatus() {
        if (!enabled) return "§c关闭";

        return switch (state) {
            case IDLE -> "§7等待数据";
            case COLLECTING -> String.format("§e收集中 %d结构 %.1f bits", collectedData.size(), getBitsCollected());
            case CRACKING -> String.format("§6破解中 %d%% %s", progressPercent.get(), progressDetail);
            case FOUND -> {
                Long ws = foundWorldSeed.get();
                if (ws != null) yield String.format("§a种子: %d", ws);
                yield String.format("§a找到 %d 个结构种子", foundStructureSeeds.get().size());
            }
            case FAILED -> "§c失败: " + progressDetail;
        };
    }
}
