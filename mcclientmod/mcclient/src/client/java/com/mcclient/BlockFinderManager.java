package com.mcclient;

import com.mojang.blaze3d.pipeline.RenderPipeline;
import com.mojang.blaze3d.platform.DepthTestFunction;
import com.mojang.blaze3d.vertex.PoseStack;
import com.mojang.blaze3d.vertex.VertexConsumer;
import net.fabricmc.fabric.api.client.rendering.v1.world.WorldRenderContext;
import net.minecraft.client.Minecraft;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.client.renderer.RenderPipelines;
import net.minecraft.client.renderer.rendertype.RenderSetup;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.chunk.LevelChunk;
import net.minecraft.world.level.chunk.LevelChunkSection;
import net.minecraft.world.level.chunk.status.ChunkStatus;
import net.minecraft.world.phys.Vec3;
import org.joml.Vector3f;

import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;

public class BlockFinderManager {
    private static BlockFinderManager instance;

    private static final RenderPipeline LINES_NO_DEPTH_PIPELINE =
        RenderPipeline.builder(RenderPipelines.LINES_SNIPPET)
            .withDepthTestFunction(DepthTestFunction.NO_DEPTH_TEST)
            .withLocation("pipeline/mcclient_lines_see_through")
            .build();

    private static final RenderType LINES_SEE_THROUGH = RenderType.create(
        "mcclient_lines_see_through",
        RenderSetup.builder(LINES_NO_DEPTH_PIPELINE).createRenderSetup()
    );

    private static final int[] HIGHLIGHT_COLORS = {
        0xFFFFD700, // Gold
        0xFFFF5050, // Red
        0xFF50FF50, // Green
        0xFF5090FF, // Blue
        0xFFFF50FF, // Magenta
        0xFF50FFFF, // Cyan
        0xFFFF8844, // Orange
        0xFFB48228, // Brown
    };

    private boolean enabled = false;
    private int scanTickCounter = 0;
    private static final int SCAN_INTERVAL = 20;
    private static final int SCAN_CHUNK_RADIUS = 4;
    private static final int MAX_BLOCKS = 5000;
    private static final int CLEANUP_DIST_SQ = 256 * 256;
    private static final float LINE_WIDTH = 2.5f;

    private int lastChunkX = Integer.MIN_VALUE;
    private int lastChunkZ = Integer.MIN_VALUE;

    private final Set<Block> targetBlocks = ConcurrentHashMap.newKeySet();
    private final ConcurrentHashMap<BlockPos, Integer> foundBlockMap = new ConcurrentHashMap<>();

    private BlockFinderManager() {}

    public static BlockFinderManager getInstance() {
        if (instance == null) instance = new BlockFinderManager();
        return instance;
    }

    // --- Target management ---

    public static Block resolveBlock(String input) {
        try {
            String fullId = input.contains(":") ? input : "minecraft:" + input;
            Identifier id = Identifier.parse(fullId);
            Block block = BuiltInRegistries.BLOCK.get(id)
                .map(ref -> ref.value()).orElse(null);
            if (block == null) return null;
            if (block == Blocks.AIR && !fullId.equals("minecraft:air")) return null;
            return block;
        } catch (Exception e) {
            return null;
        }
    }

    public void setTarget(Block block) {
        targetBlocks.clear();
        targetBlocks.add(block);
        triggerRescan();
    }

    public void addTarget(Block block) {
        targetBlocks.add(block);
        triggerRescan();
    }

    public void removeTarget(Block block) {
        targetBlocks.remove(block);
        triggerRescan();
    }

    public void clearTargets() {
        targetBlocks.clear();
        foundBlockMap.clear();
    }

    public Set<Block> getTargetBlocks() {
        return targetBlocks;
    }

    public String getTargetNames() {
        if (targetBlocks.isEmpty()) return "无";
        StringBuilder sb = new StringBuilder();
        for (Block block : targetBlocks) {
            if (!sb.isEmpty()) sb.append(", ");
            Identifier id = BuiltInRegistries.BLOCK.getKey(block);
            sb.append(id != null ? id.getPath() : "?");
        }
        return sb.toString();
    }

    private int getBlockColor(Block block) {
        return HIGHLIGHT_COLORS[Math.abs(System.identityHashCode(block)) % HIGHLIGHT_COLORS.length];
    }

    private void triggerRescan() {
        foundBlockMap.clear();
        scanTickCounter = SCAN_INTERVAL;
    }

    // --- Tick/scan ---

    public void tick() {
        if (!enabled || targetBlocks.isEmpty()) return;

        Minecraft mc = Minecraft.getInstance();
        LocalPlayer player = mc.player;
        if (player == null) return;

        int curChunkX = player.blockPosition().getX() >> 4;
        int curChunkZ = player.blockPosition().getZ() >> 4;

        if (curChunkX != lastChunkX || curChunkZ != lastChunkZ) {
            lastChunkX = curChunkX;
            lastChunkZ = curChunkZ;
            scanTickCounter = SCAN_INTERVAL;
        }

        scanTickCounter++;
        if (scanTickCounter >= SCAN_INTERVAL) {
            scanTickCounter = 0;
            scanNearby(player);
        }
    }

    private void scanNearby(LocalPlayer player) {
        if (player.level() == null || targetBlocks.isEmpty()) return;

        BlockPos center = player.blockPosition();
        int centerCX = center.getX() >> 4;
        int centerCZ = center.getZ() >> 4;
        int sectionsPerChunk = player.level().getSectionsCount();
        int minY = player.level().getMinY();

        int scanMinX = (centerCX - SCAN_CHUNK_RADIUS) * 16;
        int scanMaxX = (centerCX + SCAN_CHUNK_RADIUS + 1) * 16;
        int scanMinZ = (centerCZ - SCAN_CHUNK_RADIUS) * 16;
        int scanMaxZ = (centerCZ + SCAN_CHUNK_RADIUS + 1) * 16;

        foundBlockMap.keySet().removeIf(pos ->
            pos.getX() >= scanMinX && pos.getX() < scanMaxX
            && pos.getZ() >= scanMinZ && pos.getZ() < scanMaxZ);

        for (int cx = centerCX - SCAN_CHUNK_RADIUS; cx <= centerCX + SCAN_CHUNK_RADIUS; cx++) {
            for (int cz = centerCZ - SCAN_CHUNK_RADIUS; cz <= centerCZ + SCAN_CHUNK_RADIUS; cz++) {
                LevelChunk chunk = (LevelChunk) player.level().getChunkSource()
                    .getChunk(cx, cz, ChunkStatus.FULL, false);
                if (chunk == null) continue;

                LevelChunkSection[] sections = chunk.getSections();
                for (int si = 0; si < sections.length && si < sectionsPerChunk; si++) {
                    LevelChunkSection section = sections[si];
                    if (section == null || section.hasOnlyAir()) continue;
                    if (!section.maybeHas(state -> targetBlocks.contains(state.getBlock()))) continue;

                    int baseY = minY + si * 16;
                    for (int x = 0; x < 16; x++) {
                        for (int y = 0; y < 16; y++) {
                            for (int z = 0; z < 16; z++) {
                                Block block = section.getBlockState(x, y, z).getBlock();
                                if (targetBlocks.contains(block)) {
                                    foundBlockMap.put(
                                        new BlockPos(cx * 16 + x, baseY + y, cz * 16 + z),
                                        getBlockColor(block));
                                }
                            }
                        }
                    }
                }
            }
        }

        if (foundBlockMap.size() > MAX_BLOCKS) {
            foundBlockMap.entrySet().stream()
                .sorted((a, b) -> {
                    double da = a.getKey().distSqr(center);
                    double db = b.getKey().distSqr(center);
                    return Double.compare(db, da);
                })
                .limit(foundBlockMap.size() - MAX_BLOCKS)
                .map(e -> e.getKey())
                .toList()
                .forEach(foundBlockMap::remove);
        }

        foundBlockMap.keySet().removeIf(pos -> {
            double dx = pos.getX() - center.getX();
            double dz = pos.getZ() - center.getZ();
            return dx * dx + dz * dz > CLEANUP_DIST_SQ;
        });
    }

    // --- Render ---

    public void render(WorldRenderContext context) {
        if (!enabled || foundBlockMap.isEmpty()) return;

        Vec3 cam = context.worldState().cameraRenderState.pos;
        PoseStack poseStack = context.matrices();
        VertexConsumer lines = context.consumers().getBuffer(LINES_SEE_THROUGH);
        PoseStack.Pose pose = poseStack.last();

        for (var entry : foundBlockMap.entrySet()) {
            BlockPos pos = entry.getKey();
            int color = entry.getValue();

            float x0 = (float)(pos.getX() - cam.x);
            float y0 = (float)(pos.getY() - cam.y);
            float z0 = (float)(pos.getZ() - cam.z);
            float x1 = x0 + 1;
            float y1 = y0 + 1;
            float z1 = z0 + 1;

            drawLine(lines, pose, x0, y0, z0, x1, y0, z0, color);
            drawLine(lines, pose, x1, y0, z0, x1, y0, z1, color);
            drawLine(lines, pose, x1, y0, z1, x0, y0, z1, color);
            drawLine(lines, pose, x0, y0, z1, x0, y0, z0, color);
            drawLine(lines, pose, x0, y1, z0, x1, y1, z0, color);
            drawLine(lines, pose, x1, y1, z0, x1, y1, z1, color);
            drawLine(lines, pose, x1, y1, z1, x0, y1, z1, color);
            drawLine(lines, pose, x0, y1, z1, x0, y1, z0, color);
            drawLine(lines, pose, x0, y0, z0, x0, y1, z0, color);
            drawLine(lines, pose, x1, y0, z0, x1, y1, z0, color);
            drawLine(lines, pose, x1, y0, z1, x1, y1, z1, color);
            drawLine(lines, pose, x0, y0, z1, x0, y1, z1, color);
        }
    }

    private void drawLine(VertexConsumer consumer, PoseStack.Pose pose,
            float x1, float y1, float z1, float x2, float y2, float z2, int color) {
        Vector3f normal = new Vector3f(x2 - x1, y2 - y1, z2 - z1).normalize();
        consumer.addVertex(pose, x1, y1, z1).setColor(color).setNormal(pose, normal).setLineWidth(LINE_WIDTH);
        consumer.addVertex(pose, x2, y2, z2).setColor(color).setNormal(pose, normal).setLineWidth(LINE_WIDTH);
    }

    // --- State ---

    public boolean isEnabled() { return enabled; }

    public void toggleEnabled() {
        enabled = !enabled;
        if (!enabled) {
            foundBlockMap.clear();
        } else {
            triggerRescan();
        }
        Mcclient.LOGGER.info("方块搜索 {}", enabled ? "启用" : "禁用");
    }

    public void setEnabled(boolean enabled) {
        this.enabled = enabled;
        if (!enabled) {
            foundBlockMap.clear();
        } else if (!targetBlocks.isEmpty()) {
            triggerRescan();
        }
    }

    public int getFoundCount() { return foundBlockMap.size(); }

    public String getFormattedStatus() {
        if (!enabled) return "关闭";
        if (targetBlocks.isEmpty()) return "§e无目标";
        return String.format("§a%d个 §7[%s]", foundBlockMap.size(), getTargetNames());
    }
}
