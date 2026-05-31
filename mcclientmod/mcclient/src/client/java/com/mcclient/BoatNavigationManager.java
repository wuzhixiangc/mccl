package com.mcclient;

import net.minecraft.client.Minecraft;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.core.BlockPos;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.monster.Enemy;
import net.minecraft.world.entity.vehicle.boat.AbstractBoat;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.material.Fluids;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.resources.sounds.SimpleSoundInstance;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.item.ItemStack;

import java.util.*;

public class BoatNavigationManager {
    private static BoatNavigationManager instance;

    private enum NavMode { BOAT, WALKING }

    private boolean enabled = false;
    private boolean controllingKeys = false;
    private boolean emergencyStop = false;

    private static final int FINE_WAYPOINT_DISTANCE = 50;
    private static final int MAX_FINE_NODES = 4000;
    private static final int COARSE_RES = 4;
    private static final int MAX_COARSE_NODES = 15000;
    private static final int SCAN_INTERVAL_TICKS = 100;
    private static final double WAYPOINT_REACH_DIST_SQ = 9.0;
    private static final double DEADZONE_DEG = 5.0;
    private static final double TURN_FIRST_THRESHOLD = 30.0;
    private static final double TURN_RESUME_THRESHOLD = 15.0;
    private static final int PATH_RECALC_INTERVAL = 60;
    private static final double WALL_PENALTY = 5.0;
    private static final int GOAL_ATTEMPTS = 7;
    private static final double OFF_PATH_DIST_SQ = 16.0;

    private static final int NO_PATH_SWITCH_THRESHOLD = 8;
    private static final int MAX_WALK_NODES = 5000;
    private static final int WALK_RECALC_INTERVAL = 40;
    private static final double WALK_REACH_DIST_SQ = 4.0;

    private static final int STUCK_CHECK_INTERVAL = 60;
    private static final double STUCK_MOVE_THRESHOLD_SQ = 4.0;
    private static final int STUCK_RECOVERY_TICKS = 100;

    private static final int[][] CARDINAL_DIRS = {
        {1, 0}, {-1, 0}, {0, 1}, {0, -1}
    };

    private List<BlockPos> currentPath = new ArrayList<>();
    private int pathIndex = 0;
    private int pathRecalcCounter = 0;

    private int stuckCheckCounter = 0;
    private double lastCheckX, lastCheckZ;
    private boolean isStuck = false;
    private int stuckTicks = 0;
    private int consecutiveStuck = 0;
    private double stuckYaw = 0;

    private Map<Long, Boolean> coarseGrid = new HashMap<>();
    private int scanCounter = 0;
    private int lastScanCX = Integer.MIN_VALUE;
    private int lastScanCZ = Integer.MIN_VALUE;
    private boolean usingCoarsePath = false;
    private double smoothedYaw = Double.NaN;

    private int targetX = 0;
    private int targetZ = 0;
    private boolean hasTarget = false;
    private boolean stopOnStructure = false;

    private NavMode navMode = NavMode.BOAT;
    private List<BlockPos> walkPath = new ArrayList<>();
    private int walkPathIndex = 0;
    private int walkRecalcCounter = 0;
    private int noWaterPathCount = 0;
    private int boatPlaceCooldown = 0;
    private int boatPickupTicks = 0;
    private int dismountTicks = 0;
    private Set<Long> deadEndCells = new HashSet<>();

    private String statusText = "等待上船";

    private static final int MONSTER_SCAN_INTERVAL = 20;
    private static final double MONSTER_ALERT_RANGE_SQ = 576.0; // 24 blocks
    private static final long MONSTER_SOUND_COOLDOWN_MS = 10000;
    private int monsterScanCounter = 0;
    private long lastMonsterAlertTime = 0;
    private int nearbyMonsterCount = 0;
    private String nearestMonsterName = "";
    private double nearestMonsterDist = 0;

    private static final int[][] DIRS = {
        {1, 0}, {-1, 0}, {0, 1}, {0, -1},
        {1, 1}, {1, -1}, {-1, 1}, {-1, -1}
    };

    private BoatNavigationManager() {}

    public static BoatNavigationManager getInstance() {
        if (instance == null) instance = new BoatNavigationManager();
        return instance;
    }

    public void tick() {
        if (!enabled) return;
        Minecraft mc = Minecraft.getInstance();
        LocalPlayer player = mc.player;
        if (player == null || mc.screen != null) {
            releaseKeys();
            return;
        }

        scanForMonsters(mc, player);

        if (navMode == NavMode.WALKING) {
            Entity vehicle = player.getVehicle();
            if (vehicle instanceof AbstractBoat) {
                navMode = NavMode.BOAT;
                walkPath.clear();
                noWaterPathCount = 0;
                currentPath.clear();
                pathRecalcCounter = PATH_RECALC_INTERVAL;
                dismountTicks = 0;
                boatPickupTicks = 0;
                deadEndCells.clear();
                lastPathEndX = lastPathEndZ = Double.NaN;
            } else if (vehicle != null) {
                if (dismountTicks > 0) {
                    dismountTicks--;
                    mc.options.keyShift.setDown(true);
                } else {
                    mc.options.keyShift.setDown(false);
                }
                statusText = "下船中...";
            } else {
                mc.options.keyShift.setDown(false);
                dismountTicks = 0;
                if (boatPickupTicks > 0) {
                    boatPickupTicks--;
                    attackNearbyBoat(mc, player, player.level());
                    statusText = "回收船中...";
                } else {
                    walkTick(mc, player);
                }
            }
            return;
        }

        Entity vehicle = player.getVehicle();
        if (!(vehicle instanceof AbstractBoat)) {
            releaseKeys();
            statusText = "等待上船";
            currentPath.clear();
            return;
        }

        navigate(mc, player, vehicle);
    }

    private void navigate(Minecraft mc, LocalPlayer player, Entity boat) {
        double px = boat.getX();
        double pz = boat.getZ();
        int boatY = (int) Math.floor(boat.getY());

        double displayDist;
        if (hasTarget) {
            double tdx = targetX - px;
            double tdz = targetZ - pz;
            displayDist = Math.sqrt(tdx * tdx + tdz * tdz);
            if (displayDist < 5) {
                releaseKeys();
                statusText = String.format("已到达 (%d, %d)", targetX, targetZ);
                currentPath.clear();
                return;
            }
        } else {
            displayDist = Math.sqrt(px * px + pz * pz);
        }

        if (stopOnStructure) {
            StructureFinder sf = StructureFinder.getInstance();
            if (sf.isEnabled() && !sf.getFoundLocations().isEmpty()) {
                releaseKeys();
                BlockPos nearest = sf.getNearestLocation();
                statusText = String.format("发现%s! (%d,%d,%d)",
                    sf.getSelectedType().displayName,
                    nearest.getX(), nearest.getY(), nearest.getZ());
                currentPath.clear();
                return;
            }
        }

        checkStuck(px, pz, boat);

        if (isStuck && stuckTicks > 0) {
            stuckTicks--;
            steerToYaw(mc, boat, stuckYaw, false);
            statusText = String.format("脱困中 %.0fm", displayDist);
            if (stuckTicks <= 0) {
                isStuck = false;
                if (consecutiveStuck >= 8 && !isBoatOnWater(player.level(), boat)) {
                    switchToWalking(mc);
                    return;
                }
            }
            return;
        }

        pathRecalcCounter++;
        boolean needRecalc = pathRecalcCounter >= PATH_RECALC_INTERVAL
            || (pathIndex >= currentPath.size() && !currentPath.isEmpty())
            || isOffPath(px, pz);

        if (needRecalc) {
            recalculatePath(player.level(), boat, boatY, px, pz, displayDist);
            pathRecalcCounter = 0;
            smoothedYaw = Double.NaN;
            if (currentPath.isEmpty() || isPathTooShort(currentPath, px, pz)) {
                noWaterPathCount++;
                markDeadEnd(px, pz);
                if (noWaterPathCount >= NO_PATH_SWITCH_THRESHOLD) {
                    if (!isBoatOnWater(player.level(), boat)) {
                        switchToWalking(mc);
                        return;
                    }
                    noWaterPathCount = Math.max(0, NO_PATH_SWITCH_THRESHOLD - 3);
                }
            } else {
                noWaterPathCount = 0;
            }
        }

        advanceWaypoint(px, pz, boat);

        double targetYaw;
        if (pathIndex < currentPath.size()) {
            BlockPos wp = findLookaheadWaypoint(player.level(), boat, boatY);
            double dx = wp.getX() + 0.5 - px;
            double dz = wp.getZ() + 0.5 - pz;
            targetYaw = Math.toDegrees(Math.atan2(-dx, dz));
            if (hasTarget) {
                statusText = String.format("航向(%d,%d) %.0fm [%d/%d]",
                    targetX, targetZ, displayDist,
                    pathIndex + 1, currentPath.size());
            } else {
                statusText = String.format("%s 离出生%.0fm [%d/%d]",
                    usingCoarsePath ? "全局" : "局部", displayDist,
                    pathIndex + 1, currentPath.size());
            }
        } else {
            if (hasTarget) {
                targetYaw = Math.toDegrees(Math.atan2(-(targetX - px), targetZ - pz));
                statusText = String.format("直航(%d,%d) %.0fm", targetX, targetZ, displayDist);
            } else {
                targetYaw = displayDist < 1 ? 0 : Math.toDegrees(Math.atan2(-px, pz));
                statusText = String.format("直行 离出生%.0fm", displayDist);
            }
        }

        emergencyStop = false;
        int waypointThreat = scanForwardObstacles(player.level(), boat, boatY, targetYaw);
        int facingThreat = scanForwardObstacles(player.level(), boat, boatY, boat.getYRot());
        int threat = Math.max(waypointThreat, facingThreat);

        if (threat == 1) {
            pathRecalcCounter += 15;
        } else if (threat == 2) {
            emergencyStop = true;
        }

        double wallBias = computeWallAvoidance(player.level(), boat, boatY);
        double adjustedYaw = targetYaw + wallBias;

        double smoothFactor = (threat > 0 || Math.abs(wallBias) > 5) ? 0.7 : 0.4;
        if (!Double.isNaN(smoothedYaw)) {
            double diff = normalizeAngle(adjustedYaw - smoothedYaw);
            smoothedYaw = smoothedYaw + diff * smoothFactor;
        } else {
            smoothedYaw = adjustedYaw;
        }

        steerToYaw(mc, boat, smoothedYaw, emergencyStop);
    }

    /**
     * Scan ahead in the TARGET direction (toward waypoint) instead of boat's
     * current facing. Center-line obstacles are the main signal; side blocks
     * only trigger close threats at very short range (1 block) to avoid
     * constant false positives when sailing parallel to a wall.
     */
    private int scanForwardObstacles(Level level, Entity boat, int boatY,
                                      double targetYaw) {
        double yawRad = Math.toRadians(targetYaw);
        double fx = -Math.sin(yawRad);
        double fz = Math.cos(yawRad);
        double rx = Math.cos(yawRad);
        double rz = Math.sin(yawRad);

        double bx = boat.getX();
        double bz = boat.getZ();

        boolean closeThreat = false;
        boolean farThreat = false;

        for (int ahead = 1; ahead <= 5; ahead++) {
            int ix = (int) Math.floor(bx + fx * ahead);
            int iz = (int) Math.floor(bz + fz * ahead);

            if (isSolidOrNoWater(level, ix, boatY, iz)) {
                if (ahead <= 2) closeThreat = true;
                else farThreat = true;
            }

            for (int side = -1; side <= 1; side += 2) {
                int sx = (int) Math.floor(bx + fx * ahead + rx * side);
                int sz = (int) Math.floor(bz + fz * ahead + rz * side);
                if (isSolidOrNoWater(level, sx, boatY, sz)) {
                    if (ahead <= 1) closeThreat = true;
                }
            }
        }

        if (closeThreat) return 2;
        if (farThreat) return 1;
        return 0;
    }

    /**
     * Check walls on each side of the boat (perpendicular to its facing)
     * and return a yaw bias to actively steer away from nearby walls.
     */
    private double computeWallAvoidance(Level level, Entity boat, int boatY) {
        double bx = boat.getX();
        double bz = boat.getZ();
        double yawRad = Math.toRadians(boat.getYRot());
        double fx = -Math.sin(yawRad);
        double fz = Math.cos(yawRad);
        double rx = Math.cos(yawRad);
        double rz = Math.sin(yawRad);

        int leftSolid = 0, rightSolid = 0;

        for (int ahead = 0; ahead <= 2; ahead++) {
            double cx = bx + fx * ahead;
            double cz = bz + fz * ahead;
            for (int side = 1; side <= 2; side++) {
                int lx = (int) Math.floor(cx - rx * side);
                int lz = (int) Math.floor(cz - rz * side);
                if (isSolidOrNoWater(level, lx, boatY, lz)) leftSolid++;

                int rix = (int) Math.floor(cx + rx * side);
                int riz = (int) Math.floor(cz + rz * side);
                if (isSolidOrNoWater(level, rix, boatY, riz)) rightSolid++;
            }
        }

        if (leftSolid > 0 && rightSolid == 0) return 20.0;
        if (rightSolid > 0 && leftSolid == 0) return -20.0;
        if (leftSolid > rightSolid) return 10.0;
        if (rightSolid > leftSolid) return -10.0;
        return 0;
    }

    private boolean isSolidOrNoWater(Level level, int x, int y, int z) {
        BlockPos pos = new BlockPos(x, y, z);
        BlockState state = level.getBlockState(pos);
        if (state.isSolidRender()) return true;
        if (hasWater(state)) return false;
        return !hasWater(level.getBlockState(pos.below()));
    }

    private boolean isOffPath(double px, double pz) {
        if (currentPath.isEmpty() || pathIndex >= currentPath.size()) return false;
        BlockPos wp = currentPath.get(pathIndex);
        double dx = wp.getX() + 0.5 - px;
        double dz = wp.getZ() + 0.5 - pz;
        return dx * dx + dz * dz > OFF_PATH_DIST_SQ;
    }

    private void recalculatePath(Level level, Entity boat, int boatY,
                                  double px, double pz, double dist) {
        int startX = (int) Math.floor(px);
        int startZ = (int) Math.floor(pz);

        int currentCX = startX >> 4;
        int currentCZ = startZ >> 4;
        scanCounter++;
        if (coarseGrid.isEmpty() || currentCX != lastScanCX
                || currentCZ != lastScanCZ || scanCounter >= SCAN_INTERVAL_TICKS) {
            scanLoadedChunks(level, boatY, startX, startZ);
            lastScanCX = currentCX;
            lastScanCZ = currentCZ;
            scanCounter = 0;
        }

        List<BlockPos> path = exploratorySearch(startX, startZ, boatY, px, pz);
        if (!path.isEmpty()) {
            currentPath = path;
            pathIndex = 0;
            usingCoarsePath = true;
            return;
        }

        double baseAngle;
        if (hasTarget) {
            baseAngle = Math.atan2(targetX - px, -(targetZ - pz));
        } else {
            double spawnDist = Math.sqrt(px * px + pz * pz);
            baseAngle = spawnDist < 1 ? 0 : Math.atan2(-px, pz);
        }
        for (int attempt = 0; attempt < GOAL_ATTEMPTS; attempt++) {
            double angleOffset = 0;
            if (attempt > 0) {
                angleOffset = ((attempt + 1) / 2) * (Math.PI / 6.0);
                if (attempt % 2 == 0) angleOffset = -angleOffset;
            }
            double angle = baseAngle + angleOffset;
            int goalX = startX + (int) (Math.sin(angle) * FINE_WAYPOINT_DISTANCE);
            int goalZ = startZ + (int) (-Math.cos(angle) * FINE_WAYPOINT_DISTANCE);

            List<BlockPos> fpath = fineAstar(level, startX, startZ, goalX, goalZ, boatY);
            if (!fpath.isEmpty()) {
                currentPath = fpath;
                pathIndex = 0;
                usingCoarsePath = false;
                return;
            }
        }

        currentPath.clear();
        pathIndex = 0;
    }

    /**
     * Exploratory Dijkstra on the coarse grid. Instead of A*-ing toward a fixed
     * goal (which can lead to dead-end bays), this expands uniformly and picks
     * the farthest REACHABLE water cell in the target direction. Dead-end cells
     * are heavily penalised so the search naturally avoids revisiting them.
     */
    private List<BlockPos> exploratorySearch(int startBlockX, int startBlockZ,
                                              int boatY, double px, double pz) {
        int sx = Math.floorDiv(startBlockX, COARSE_RES);
        int sz = Math.floorDiv(startBlockZ, COARSE_RES);
        long startKey = packXZ(sx, sz);

        double dirX, dirZ;
        if (hasTarget) {
            double dx = targetX - px, dz = targetZ - pz;
            double d = Math.sqrt(dx * dx + dz * dz);
            dirX = d > 0 ? dx / d : 1;
            dirZ = d > 0 ? dz / d : 0;
        } else {
            double d = Math.sqrt(px * px + pz * pz);
            dirX = d > 1 ? px / d : 1;
            dirZ = d > 1 ? pz / d : 0;
        }

        Map<Long, Double> gScores = new HashMap<>();
        Map<Long, Long> cameFrom = new HashMap<>();
        PriorityQueue<long[]> open = new PriorityQueue<>(
            Comparator.comparingDouble(a -> Double.longBitsToDouble(a[1])));
        Set<Long> closed = new HashSet<>();

        gScores.put(startKey, 0.0);
        open.add(new long[]{startKey, 0L});

        // Also seed all immediate navigable neighbors so the search can
        // escape even when the starting cell itself is non-navigable.
        for (int[] d : DIRS) {
            int nx = sx + d[0], nz = sz + d[1];
            long nk = packXZ(nx, nz);
            Boolean nav = coarseGrid.get(nk);
            if (nav != null && nav) {
                double cost = (d[0] != 0 && d[1] != 0) ? 1.414 : 1.0;
                gScores.put(nk, cost);
                cameFrom.put(nk, startKey);
                open.add(new long[]{nk, Double.doubleToLongBits(cost)});
            }
        }

        long bestKey = startKey;
        double bestScore = Double.NEGATIVE_INFINITY;
        int expanded = 0;

        while (!open.isEmpty() && expanded < MAX_COARSE_NODES) {
            long[] entry = open.poll();
            long curKey = entry[0];
            if (closed.contains(curKey)) continue;
            closed.add(curKey);
            expanded++;

            int cx = unpackX(curKey);
            int cz = unpackZ(curKey);

            double nodeX = cx * COARSE_RES + COARSE_RES / 2.0 - px;
            double nodeZ = cz * COARSE_RES + COARSE_RES / 2.0 - pz;
            double projection = nodeX * dirX + nodeZ * dirZ;
            double nodeDist = Math.sqrt(nodeX * nodeX + nodeZ * nodeZ);

            if (nodeDist > 4) {
                double score = projection;
                if (deadEndCells.contains(curKey)) score -= 1000;
                if (score > bestScore) {
                    bestScore = score;
                    bestKey = curKey;
                }
            }

            double curG = gScores.get(curKey);
            for (int[] d : DIRS) {
                int nx = cx + d[0], nz = cz + d[1];
                long nk = packXZ(nx, nz);
                if (closed.contains(nk)) continue;
                Boolean nav = coarseGrid.get(nk);
                if (nav == null || !nav) continue;

                double moveCost = (d[0] != 0 && d[1] != 0) ? 1.414 : 1.0;
                int adjWalls = 0;
                for (int[] dd : DIRS) {
                    Boolean adjNav = coarseGrid.get(packXZ(nx + dd[0], nz + dd[1]));
                    if (adjNav == null || !adjNav) adjWalls++;
                }
                moveCost += adjWalls * 2.0;

                double tentG = curG + moveCost;
                Double existG = gScores.get(nk);
                if (existG != null && tentG >= existG) continue;

                gScores.put(nk, tentG);
                cameFrom.put(nk, curKey);
                open.add(new long[]{nk, Double.doubleToLongBits(tentG)});
            }
        }

        if (bestKey != startKey) {
            return reconstructCoarsePath(cameFrom, bestKey, boatY);
        }
        return Collections.emptyList();
    }

    private void markDeadEnd(double px, double pz) {
        int cx = Math.floorDiv((int) Math.floor(px), COARSE_RES);
        int cz = Math.floorDiv((int) Math.floor(pz), COARSE_RES);
        for (int dx = -2; dx <= 2; dx++) {
            for (int dz = -2; dz <= 2; dz++) {
                deadEndCells.add(packXZ(cx + dx, cz + dz));
            }
        }
    }

    /**
     * Pre-scan all loaded chunks at coarse resolution to build a navigability grid.
     * Each coarse cell represents a COARSE_RES x COARSE_RES block area.
     */
    private void scanLoadedChunks(Level level, int boatY, int centerX, int centerZ) {
        coarseGrid.clear();
        Minecraft mc = Minecraft.getInstance();
        int renderDist = mc.options.renderDistance().get();
        int scanBlocks = renderDist * 16;
        int minCX = Math.floorDiv(centerX - scanBlocks, COARSE_RES);
        int maxCX = Math.floorDiv(centerX + scanBlocks, COARSE_RES);
        int minCZ = Math.floorDiv(centerZ - scanBlocks, COARSE_RES);
        int maxCZ = Math.floorDiv(centerZ + scanBlocks, COARSE_RES);

        for (int cx = minCX; cx <= maxCX; cx++) {
            for (int cz = minCZ; cz <= maxCZ; cz++) {
                int bx = cx * COARSE_RES;
                int bz = cz * COARSE_RES;
                coarseGrid.put(packXZ(cx, cz), isCoarseCellNavigable(level, bx, boatY, bz));
            }
        }
    }

    private boolean isCoarseCellNavigable(Level level, int baseX, int y, int baseZ) {
        int half = COARSE_RES / 2;
        if (!isWaterOrAboveWater(level, baseX + half, y, baseZ + half)) return false;
        int[][] corners = {{0, 0}, {COARSE_RES - 1, 0},
                           {0, COARSE_RES - 1}, {COARSE_RES - 1, COARSE_RES - 1}};
        int solidCount = 0;
        for (int[] c : corners) {
            BlockPos pos = new BlockPos(baseX + c[0], y, baseZ + c[1]);
            if (level.getBlockState(pos).isSolidRender()) solidCount++;
            if (level.getBlockState(pos.above()).isSolidRender()) solidCount++;
        }
        return solidCount <= 4;
    }

    private boolean isWaterOrAboveWater(Level level, int x, int y, int z) {
        BlockPos pos = new BlockPos(x, y, z);
        BlockState state = level.getBlockState(pos);
        if (state.isSolidRender()) return false;
        if (hasWater(state)) return true;
        return hasWater(level.getBlockState(pos.below()));
    }

    /**
     * A* on the pre-scanned coarse grid. Operates in coarse coordinates
     * (each unit = COARSE_RES blocks). Much larger search space than fine A*.
     */
    private List<BlockPos> coarseAstar(int startBlockX, int startBlockZ,
                                        int goalBlockX, int goalBlockZ, int boatY) {
        int sx = Math.floorDiv(startBlockX, COARSE_RES);
        int sz = Math.floorDiv(startBlockZ, COARSE_RES);
        int gx = Math.floorDiv(goalBlockX, COARSE_RES);
        int gz = Math.floorDiv(goalBlockZ, COARSE_RES);

        long startKey = packXZ(sx, sz);
        Map<Long, double[]> scores = new HashMap<>();
        Map<Long, Long> cameFrom = new HashMap<>();
        PriorityQueue<long[]> open = new PriorityQueue<>(
            Comparator.comparingDouble(a -> Double.longBitsToDouble(a[1])));

        double h0 = heuristic(sx, sz, gx, gz);
        scores.put(startKey, new double[]{0, h0});
        open.add(new long[]{startKey, Double.doubleToLongBits(h0)});

        Set<Long> closed = new HashSet<>();
        int expanded = 0;
        long bestKey = startKey;
        double bestH = h0;

        while (!open.isEmpty() && expanded < MAX_COARSE_NODES) {
            long[] entry = open.poll();
            long curKey = entry[0];

            if (closed.contains(curKey)) continue;
            closed.add(curKey);
            expanded++;

            int cx = unpackX(curKey);
            int cz = unpackZ(curKey);

            double curH = heuristic(cx, cz, gx, gz);
            if (curH < bestH) {
                bestH = curH;
                bestKey = curKey;
            }

            if (Math.abs(cx - gx) <= 1 && Math.abs(cz - gz) <= 1) {
                return reconstructCoarsePath(cameFrom, curKey, boatY);
            }

            double curG = scores.get(curKey)[0];

            for (int[] d : DIRS) {
                int nx = cx + d[0];
                int nz = cz + d[1];
                long nk = packXZ(nx, nz);

                if (closed.contains(nk)) continue;
                Boolean nav = coarseGrid.get(nk);
                if (nav == null || !nav) continue;

                double moveCost = (d[0] != 0 && d[1] != 0) ? 1.414 : 1.0;

                int adjWalls = 0;
                for (int[] dd : DIRS) {
                    long adjKey = packXZ(nx + dd[0], nz + dd[1]);
                    Boolean adjNav = coarseGrid.get(adjKey);
                    if (adjNav == null || !adjNav) adjWalls++;
                }
                moveCost += adjWalls * 3.0;

                double tentG = curG + moveCost;
                double[] existing = scores.get(nk);
                if (existing != null && tentG >= existing[0]) continue;

                double f = tentG + heuristic(nx, nz, gx, gz);
                scores.put(nk, new double[]{tentG, f});
                cameFrom.put(nk, curKey);
                open.add(new long[]{nk, Double.doubleToLongBits(f)});
            }
        }

        if (bestKey != startKey) {
            return reconstructCoarsePath(cameFrom, bestKey, boatY);
        }
        return Collections.emptyList();
    }

    private List<BlockPos> reconstructCoarsePath(Map<Long, Long> cameFrom,
                                                  long endKey, int y) {
        LinkedList<BlockPos> path = new LinkedList<>();
        long cur = endKey;
        while (cameFrom.containsKey(cur)) {
            int bx = unpackX(cur) * COARSE_RES + COARSE_RES / 2;
            int bz = unpackZ(cur) * COARSE_RES + COARSE_RES / 2;
            path.addFirst(new BlockPos(bx, y, bz));
            cur = cameFrom.get(cur);
        }
        return smoothPath(path);
    }

    private List<BlockPos> fineAstar(Level level, int sx, int sz, int gx, int gz, int boatY) {
        long startKey = packXZ(sx, sz);

        Map<Long, double[]> scores = new HashMap<>();
        Map<Long, Long> cameFrom = new HashMap<>();
        PriorityQueue<long[]> open = new PriorityQueue<>(
            Comparator.comparingDouble(a -> Double.longBitsToDouble(a[1])));

        double h0 = heuristic(sx, sz, gx, gz);
        scores.put(startKey, new double[]{0, h0});
        open.add(new long[]{startKey, Double.doubleToLongBits(h0)});

        Set<Long> closed = new HashSet<>();
        int expanded = 0;
        long bestKey = startKey;
        double bestH = h0;

        while (!open.isEmpty() && expanded < MAX_FINE_NODES) {
            long[] entry = open.poll();
            long curKey = entry[0];

            if (closed.contains(curKey)) continue;
            closed.add(curKey);
            expanded++;

            int cx = unpackX(curKey);
            int cz = unpackZ(curKey);

            double curH = heuristic(cx, cz, gx, gz);
            if (curH < bestH) {
                bestH = curH;
                bestKey = curKey;
            }

            if (Math.abs(cx - gx) <= 2 && Math.abs(cz - gz) <= 2) {
                return reconstructPath(cameFrom, curKey, boatY);
            }

            double curG = scores.get(curKey)[0];

            for (int[] d : DIRS) {
                int nx = cx + d[0];
                int nz = cz + d[1];
                long nk = packXZ(nx, nz);

                if (closed.contains(nk)) continue;
                if (!isNavigable(level, nx, boatY, nz)) continue;

                double moveCost = (d[0] != 0 && d[1] != 0) ? 1.414 : 1.0;
                moveCost += wallProximityPenalty(level, nx, boatY, nz);

                double tentG = curG + moveCost;
                double[] existing = scores.get(nk);
                if (existing != null && tentG >= existing[0]) continue;

                double f = tentG + heuristic(nx, nz, gx, gz);
                scores.put(nk, new double[]{tentG, f});
                cameFrom.put(nk, curKey);
                open.add(new long[]{nk, Double.doubleToLongBits(f)});
            }
        }

        if (bestKey != startKey) {
            return reconstructPath(cameFrom, bestKey, boatY);
        }
        return Collections.emptyList();
    }

    private double wallProximityPenalty(Level level, int x, int y, int z) {
        int walls = 0;
        for (int[] d : DIRS) {
            BlockPos adj = new BlockPos(x + d[0], y, z + d[1]);
            if (level.getBlockState(adj).isSolidRender()) walls++;
        }
        return walls * WALL_PENALTY;
    }

    private List<BlockPos> reconstructPath(Map<Long, Long> cameFrom, long endKey, int y) {
        LinkedList<BlockPos> path = new LinkedList<>();
        long cur = endKey;
        while (cameFrom.containsKey(cur)) {
            path.addFirst(new BlockPos(unpackX(cur), y, unpackZ(cur)));
            cur = cameFrom.get(cur);
        }
        return smoothPath(path);
    }

    private List<BlockPos> smoothPath(List<BlockPos> raw) {
        if (raw.size() <= 2) return raw;
        List<BlockPos> smoothed = new ArrayList<>();
        smoothed.add(raw.get(0));
        int i = 0;
        while (i < raw.size() - 1) {
            int furthest = i + 1;
            for (int j = i + 2; j < raw.size(); j++) {
                if (hasCorridorLineOfSight(raw.get(i), raw.get(j))) {
                    furthest = j;
                }
            }
            smoothed.add(raw.get(furthest));
            i = furthest;
        }
        return smoothed;
    }

    /**
     * Corridor line-of-sight: checks center line plus two offset lines
     * perpendicular to the travel direction, ensuring a ~3-block-wide path.
     */
    private boolean hasCorridorLineOfSight(BlockPos a, BlockPos b) {
        int dx = b.getX() - a.getX();
        int dz = b.getZ() - a.getZ();
        int steps = Math.max(Math.abs(dx), Math.abs(dz));
        if (steps == 0) return true;

        Minecraft mc = Minecraft.getInstance();
        if (mc.player == null) return false;
        Level level = mc.player.level();
        int y = a.getY();

        double len = Math.sqrt((double) dx * dx + (double) dz * dz);
        double perpX = -dz / len;
        double perpZ = dx / len;

        for (int s = 1; s < steps; s++) {
            double cx = a.getX() + (double) dx * s / steps;
            double cz = a.getZ() + (double) dz * s / steps;

            int x0 = (int) Math.floor(cx);
            int z0 = (int) Math.floor(cz);
            if (!isNavigable(level, x0, y, z0)) return false;

            int xL = (int) Math.floor(cx + perpX);
            int zL = (int) Math.floor(cz + perpZ);
            if (isSolidOrNoWater(level, xL, y, zL)) return false;

            int xR = (int) Math.floor(cx - perpX);
            int zR = (int) Math.floor(cz - perpZ);
            if (isSolidOrNoWater(level, xR, y, zR)) return false;
        }
        return true;
    }

    private void advanceWaypoint(double px, double pz, Entity boat) {
        double yawRad = Math.toRadians(boat.getYRot());
        double fx = -Math.sin(yawRad);
        double fz = Math.cos(yawRad);

        while (pathIndex < currentPath.size()) {
            BlockPos wp = currentPath.get(pathIndex);
            double dx = wp.getX() + 0.5 - px;
            double dz = wp.getZ() + 0.5 - pz;
            double distSq = dx * dx + dz * dz;

            if (distSq <= WAYPOINT_REACH_DIST_SQ) {
                pathIndex++;
                continue;
            }

            if (pathIndex + 1 < currentPath.size() && distSq < 25.0) {
                double dot = dx * fx + dz * fz;
                if (dot < 0) {
                    pathIndex++;
                    continue;
                }
            }

            break;
        }
    }

    private BlockPos findLookaheadWaypoint(Level level, Entity boat, int boatY) {
        int lookIdx = pathIndex;
        BlockPos cur = BlockPos.containing(boat.getX(), boatY, boat.getZ());
        for (int i = pathIndex + 1; i < Math.min(pathIndex + 8, currentPath.size()); i++) {
            BlockPos wp = currentPath.get(i);
            if (hasCorridorLineOfSight(cur, wp)) {
                lookIdx = i;
            }
        }
        return currentPath.get(lookIdx);
    }

    private void checkStuck(double px, double pz, Entity boat) {
        stuckCheckCounter++;
        if (stuckCheckCounter < STUCK_CHECK_INTERVAL) return;
        stuckCheckCounter = 0;

        double dxSq = (px - lastCheckX) * (px - lastCheckX)
            + (pz - lastCheckZ) * (pz - lastCheckZ);

        if (dxSq < STUCK_MOVE_THRESHOLD_SQ && controllingKeys) {
            consecutiveStuck++;
            isStuck = true;
            stuckTicks = STUCK_RECOVERY_TICKS;
            double turnDir = (consecutiveStuck % 2 == 0) ? 1 : -1;
            double turnAmount = 90 + Math.min(consecutiveStuck * 30, 90);
            stuckYaw = boat.getYRot() + turnDir * turnAmount;
            currentPath.clear();
        } else {
            consecutiveStuck = 0;
            isStuck = false;
        }
        lastCheckX = px;
        lastCheckZ = pz;
    }

    /**
     * Boat-width-aware navigability: checks center block for water, 4 cardinal
     * neighbors for solid blocks (boat clearance), and overhead at Y+1.
     * Also filters narrow passages: 3+ solid neighbors out of 8 = impassable.
     */
    private boolean isNavigable(Level level, int x, int y, int z) {
        BlockPos center = new BlockPos(x, y, z);
        BlockState state = level.getBlockState(center);
        if (state.isSolidRender()) return false;
        boolean centerWater = hasWater(state);
        if (!centerWater) {
            BlockState below = level.getBlockState(center.below());
            if (!hasWater(below)) return false;
        }

        if (level.getBlockState(new BlockPos(x, y + 1, z)).isSolidRender()) return false;

        for (int[] d : CARDINAL_DIRS) {
            BlockPos adj = new BlockPos(x + d[0], y, z + d[1]);
            if (level.getBlockState(adj).isSolidRender()) return false;
            if (level.getBlockState(adj.above()).isSolidRender()) return false;
        }

        int solidCount = 0;
        for (int[] d : DIRS) {
            BlockPos adj = new BlockPos(x + d[0], y, z + d[1]);
            if (level.getBlockState(adj).isSolidRender()) solidCount++;
        }
        if (solidCount >= 3) return false;

        return true;
    }

    private boolean hasWater(BlockState state) {
        Fluid fluid = state.getFluidState().getType();
        return fluid == Fluids.WATER || fluid == Fluids.FLOWING_WATER;
    }

    /**
     * Steer the boat. When forceStop is true or the angle difference exceeds
     * TURN_FIRST_THRESHOLD, release forward to turn in place first.
     */
    private void steerToYaw(Minecraft mc, Entity boat, double targetYaw, boolean forceStop) {
        double currentYaw = boat.getYRot();
        double diff = normalizeAngle(targetYaw - currentYaw);
        double absDiff = Math.abs(diff);

        controllingKeys = true;

        boolean shouldStop = forceStop || absDiff > TURN_FIRST_THRESHOLD;
        boolean aligned = absDiff < TURN_RESUME_THRESHOLD;
        mc.options.keyUp.setDown(!shouldStop || aligned);

        if (diff > DEADZONE_DEG) {
            mc.options.keyRight.setDown(true);
            mc.options.keyLeft.setDown(false);
        } else if (diff < -DEADZONE_DEG) {
            mc.options.keyLeft.setDown(true);
            mc.options.keyRight.setDown(false);
        } else {
            mc.options.keyLeft.setDown(false);
            mc.options.keyRight.setDown(false);
        }
    }

    private static double normalizeAngle(double angle) {
        angle = angle % 360;
        if (angle > 180) angle -= 360;
        if (angle < -180) angle += 360;
        return angle;
    }

    private static double heuristic(int x1, int z1, int x2, int z2) {
        int dx = Math.abs(x1 - x2);
        int dz = Math.abs(z1 - z2);
        return Math.max(dx, dz) + 0.414 * Math.min(dx, dz);
    }

    private static long packXZ(int x, int z) {
        return ((long) x << 32) | (z & 0xFFFFFFFFL);
    }

    private static int unpackX(long packed) {
        return (int) (packed >> 32);
    }

    private static int unpackZ(long packed) {
        return (int) packed;
    }

    private boolean isBoatOnWater(Level level, Entity boat) {
        BlockPos pos = boat.blockPosition();
        return hasWater(level.getBlockState(pos)) || hasWater(level.getBlockState(pos.below()));
    }

    private void scanForMonsters(Minecraft mc, LocalPlayer player) {
        monsterScanCounter++;
        if (monsterScanCounter < MONSTER_SCAN_INTERVAL) return;
        monsterScanCounter = 0;

        if (!(mc.level instanceof ClientLevel clientLevel)) {
            nearbyMonsterCount = 0;
            return;
        }

        int count = 0;
        double closestDistSq = Double.MAX_VALUE;
        String closestName = "";

        for (Entity e : clientLevel.entitiesForRendering()) {
            if (!(e instanceof Enemy) || !e.isAlive()) continue;
            double distSq = e.distanceToSqr(player);
            if (distSq > MONSTER_ALERT_RANGE_SQ) continue;
            count++;
            if (distSq < closestDistSq) {
                closestDistSq = distSq;
                closestName = e.getType().getDescription().getString();
            }
        }

        nearbyMonsterCount = count;
        if (count > 0) {
            nearestMonsterName = closestName;
            nearestMonsterDist = Math.sqrt(closestDistSq);

            long now = System.currentTimeMillis();
            if (now - lastMonsterAlertTime >= MONSTER_SOUND_COOLDOWN_MS) {
                lastMonsterAlertTime = now;
                try {
                    mc.getSoundManager().play(SimpleSoundInstance.forUI(
                        SoundEvents.EXPERIENCE_ORB_PICKUP, 0.5f));
                } catch (Exception ignored) {}
            }
        }
    }

    // === Walking Mode (land traversal to find water) ===

    private void switchToWalking(Minecraft mc) {
        navMode = NavMode.WALKING;
        releaseKeys();
        dismountTicks = 5;
        walkPath.clear();
        walkPathIndex = 0;
        walkRecalcCounter = 0;
        boatPlaceCooldown = 0;
        noWaterPathCount = 0;
        consecutiveStuck = 0;
        isStuck = false;
        boatPickupTicks = 20;
    }

    private double lastPathEndX = Double.NaN, lastPathEndZ = Double.NaN;

    private boolean isPathTooShort(List<BlockPos> path, double px, double pz) {
        if (path.size() < 2) return true;
        BlockPos last = path.get(path.size() - 1);
        double dx = last.getX() + 0.5 - px;
        double dz = last.getZ() + 0.5 - pz;
        double distSq = dx * dx + dz * dz;
        if (distSq < 225) return true;

        double dirX, dirZ;
        if (hasTarget) {
            double tdx = targetX - px, tdz = targetZ - pz;
            double td = Math.sqrt(tdx * tdx + tdz * tdz);
            dirX = td > 0 ? tdx / td : 1;
            dirZ = td > 0 ? tdz / td : 0;
        } else {
            double d = Math.sqrt(px * px + pz * pz);
            dirX = d > 1 ? px / d : 1;
            dirZ = d > 1 ? pz / d : 0;
        }
        double forwardProgress = dx * dirX + dz * dirZ;
        double totalDist = Math.sqrt(distSq);
        if (forwardProgress < totalDist * 0.2) return true;

        double ex = last.getX() + 0.5, ez = last.getZ() + 0.5;
        if (!Double.isNaN(lastPathEndX)) {
            double ddx = ex - lastPathEndX, ddz = ez - lastPathEndZ;
            if (ddx * ddx + ddz * ddz < 400) {
                lastPathEndX = ex;
                lastPathEndZ = ez;
                return true;
            }
        }
        lastPathEndX = ex;
        lastPathEndZ = ez;
        return false;
    }

    private void attackNearbyBoat(Minecraft mc, LocalPlayer player, Level level) {
        if (!(level instanceof ClientLevel clientLevel)) return;
        Entity nearest = null;
        double nearestDist = 25.0;
        for (Entity e : clientLevel.entitiesForRendering()) {
            if (e instanceof AbstractBoat) {
                double d = e.distanceToSqr(player);
                if (d < nearestDist) {
                    nearestDist = d;
                    nearest = e;
                }
            }
        }
        if (nearest != null) {
            player.setYRot((float) Math.toDegrees(Math.atan2(
                -(nearest.getX() - player.getX()),
                nearest.getZ() - player.getZ())));
            mc.gameMode.attack(player, nearest);
        }
    }

    private void walkTick(Minecraft mc, LocalPlayer player) {
        if (stopOnStructure) {
            StructureFinder sf = StructureFinder.getInstance();
            if (sf.isEnabled() && !sf.getFoundLocations().isEmpty()) {
                releaseKeys();
                BlockPos nearest = sf.getNearestLocation();
                statusText = String.format("发现%s! (%d,%d,%d)",
                    sf.getSelectedType().displayName,
                    nearest.getX(), nearest.getY(), nearest.getZ());
                walkPath.clear();
                return;
            }
        }

        Level level = player.level();
        double px = player.getX();
        double pz = player.getZ();
        BlockPos playerPos = player.blockPosition();

        if (hasTarget) {
            double tdx = targetX - px;
            double tdz = targetZ - pz;
            if (tdx * tdx + tdz * tdz < 25) {
                releaseKeys();
                statusText = String.format("已到达 (%d, %d)", targetX, targetZ);
                walkPath.clear();
                return;
            }
        }

        if (isNearBoatableWater(level, playerPos)) {
            int boatSlot = findBoatSlot(player);
            if (boatSlot >= 0) {
                boatPlaceCooldown--;
                if (boatPlaceCooldown <= 0) {
                    boatPlaceCooldown = 20;
                    tryPlaceAndEnterBoat(mc, player, level, boatSlot);
                }
                tryEnterNearbyBoat(mc, player, level);
                if (player.getVehicle() instanceof AbstractBoat) return;
            }
        }

        int pcx = playerPos.getX() >> 4;
        int pcz = playerPos.getZ() >> 4;
        if (coarseGrid.isEmpty() || pcx != lastScanCX || pcz != lastScanCZ) {
            scanLoadedChunks(level, playerPos.getY(), playerPos.getX(), playerPos.getZ());
            lastScanCX = pcx;
            lastScanCZ = pcz;
        }

        walkRecalcCounter++;
        if (walkPath.isEmpty() || walkPathIndex >= walkPath.size()
                || walkRecalcCounter >= WALK_RECALC_INTERVAL) {
            recalculateWalkPath(level, player);
            walkRecalcCounter = 0;
        }

        while (walkPathIndex < walkPath.size()) {
            BlockPos wp = walkPath.get(walkPathIndex);
            double dx = wp.getX() + 0.5 - px;
            double dz = wp.getZ() + 0.5 - pz;
            if (dx * dx + dz * dz <= WALK_REACH_DIST_SQ) {
                walkPathIndex++;
            } else {
                break;
            }
        }

        double dist = hasTarget
            ? Math.sqrt((targetX - px) * (targetX - px) + (targetZ - pz) * (targetZ - pz))
            : Math.sqrt(px * px + pz * pz);

        boolean nearWater = isNearBoatableWater(level, playerPos);
        String boatHint = nearWater && findBoatSlot(player) < 0 ? " [需要船]" : "";

        if (walkPathIndex < walkPath.size()) {
            BlockPos wp = walkPath.get(walkPathIndex);
            double dx = wp.getX() + 0.5 - px;
            double dz = wp.getZ() + 0.5 - pz;
            double targetYaw = Math.toDegrees(Math.atan2(-dx, dz));
            boolean needJump = wp.getY() > playerPos.getY();
            steerWalking(mc, player, targetYaw, needJump);
            statusText = String.format("步行 %.0fm [%d/%d]%s",
                dist, walkPathIndex + 1, walkPath.size(), boatHint);
        } else {
            double targetYaw;
            if (hasTarget) {
                targetYaw = Math.toDegrees(Math.atan2(-(targetX - px), targetZ - pz));
            } else {
                double d = Math.sqrt(px * px + pz * pz);
                targetYaw = d < 1 ? 0 : Math.toDegrees(Math.atan2(-px, pz));
            }
            steerWalking(mc, player, targetYaw, false);
            statusText = String.format("步行寻路 %.0fm%s", dist, boatHint);
        }
    }

    private void recalculateWalkPath(Level level, LocalPlayer player) {
        BlockPos start = player.blockPosition();
        BlockPos goal = findWaterGoal(player.getX(), player.getZ(), start.getY());

        if (goal != null) {
            walkPath = walkAstar3D(level, start, goal);
        } else {
            double px = player.getX(), pz = player.getZ();
            double dirX, dirZ;
            if (hasTarget) {
                dirX = targetX - px;
                dirZ = targetZ - pz;
            } else {
                double d = Math.sqrt(px * px + pz * pz);
                dirX = d > 1 ? px / d : 1;
                dirZ = d > 1 ? pz / d : 0;
            }
            double len = Math.sqrt(dirX * dirX + dirZ * dirZ);
            if (len > 0) { dirX /= len; dirZ /= len; }
            BlockPos straightGoal = new BlockPos(
                (int)(px + dirX * 80), start.getY(), (int)(pz + dirZ * 80));
            walkPath = walkAstar3D(level, start, straightGoal);
        }
        walkPathIndex = 0;
    }

    private BlockPos findWaterGoal(double px, double pz, int playerY) {
        double dirX, dirZ;
        if (hasTarget) {
            double dx = targetX - px, dz = targetZ - pz;
            double d = Math.sqrt(dx * dx + dz * dz);
            dirX = d > 0 ? dx / d : 1;
            dirZ = d > 0 ? dz / d : 0;
        } else {
            double d = Math.sqrt(px * px + pz * pz);
            dirX = d > 1 ? px / d : 1;
            dirZ = d > 1 ? pz / d : 0;
        }

        BlockPos best = null;
        double bestScore = Double.NEGATIVE_INFINITY;

        for (Map.Entry<Long, Boolean> entry : coarseGrid.entrySet()) {
            if (!entry.getValue()) continue;
            int cellX = unpackX(entry.getKey()) * COARSE_RES + COARSE_RES / 2;
            int cellZ = unpackZ(entry.getKey()) * COARSE_RES + COARSE_RES / 2;
            double dx = cellX - px, dz = cellZ - pz;
            double distSq = dx * dx + dz * dz;
            if (distSq < 400) continue;
            double dist = Math.sqrt(distSq);
            double dot = (dx * dirX + dz * dirZ) / dist;
            if (dot < 0.2) continue;
            double score = dot * 100 - dist * 0.1;
            if (score > bestScore) {
                bestScore = score;
                best = new BlockPos(cellX, playerY, cellZ);
            }
        }
        return best;
    }

    private List<BlockPos> walkAstar3D(Level level, BlockPos start, BlockPos goal) {
        long startKey = start.asLong();
        Map<Long, Double> gScores = new HashMap<>();
        Map<Long, Long> cameFrom = new HashMap<>();
        PriorityQueue<long[]> open = new PriorityQueue<>(
            Comparator.comparingDouble(a -> Double.longBitsToDouble(a[1])));
        Set<Long> closed = new HashSet<>();

        double h0 = walkHeuristic(start, goal);
        gScores.put(startKey, 0.0);
        open.add(new long[]{startKey, Double.doubleToLongBits(h0)});

        int expanded = 0;
        long bestKey = startKey;
        double bestH = h0;

        while (!open.isEmpty() && expanded < MAX_WALK_NODES) {
            long[] entry = open.poll();
            long curKey = entry[0];
            if (closed.contains(curKey)) continue;
            closed.add(curKey);
            expanded++;

            BlockPos cur = BlockPos.of(curKey);
            double curH = walkHeuristic(cur, goal);
            if (curH < bestH) { bestH = curH; bestKey = curKey; }

            if (Math.abs(cur.getX() - goal.getX()) <= 2
                    && Math.abs(cur.getZ() - goal.getZ()) <= 2) {
                return reconstructWalkPath(cameFrom, curKey);
            }

            double curG = gScores.get(curKey);
            int cx = cur.getX(), cy = cur.getY(), cz = cur.getZ();

            for (int[] d : DIRS) {
                int nx = cx + d[0], nz = cz + d[1];
                double hDist = (d[0] != 0 && d[1] != 0) ? 1.414 : 1.0;

                for (int dy = 1; dy >= -3; dy--) {
                    int ny = cy + dy;
                    if (!isWalkable(level, nx, ny, nz)) continue;

                    if (dy > 0 && level.getBlockState(
                            new BlockPos(cx, cy + 2, cz)).isSolidRender()) continue;

                    if (dy < -1) {
                        boolean canFall = true;
                        for (int fy = cy; fy > cy + dy; fy--) {
                            if (level.getBlockState(
                                    new BlockPos(nx, fy, nz)).isSolidRender()) {
                                canFall = false;
                                break;
                            }
                        }
                        if (!canFall) continue;
                    }

                    double moveCost = hDist;
                    if (dy > 0) moveCost += 0.5;
                    if (dy < 0) moveCost += Math.abs(dy) * 0.3;

                    long nk = new BlockPos(nx, ny, nz).asLong();
                    if (closed.contains(nk)) continue;
                    double tentG = curG + moveCost;
                    Double existG = gScores.get(nk);
                    if (existG != null && tentG >= existG) continue;

                    double f = tentG + walkHeuristic(new BlockPos(nx, ny, nz), goal);
                    gScores.put(nk, tentG);
                    cameFrom.put(nk, curKey);
                    open.add(new long[]{nk, Double.doubleToLongBits(f)});
                    break;
                }
            }
        }

        if (bestKey != startKey) {
            return reconstructWalkPath(cameFrom, bestKey);
        }
        return Collections.emptyList();
    }

    private boolean isWalkable(Level level, int x, int y, int z) {
        BlockState below = level.getBlockState(new BlockPos(x, y - 1, z));
        if (below.isAir()) return false;
        if (level.getBlockState(new BlockPos(x, y, z)).isSolidRender()) return false;
        if (level.getBlockState(new BlockPos(x, y + 1, z)).isSolidRender()) return false;
        return true;
    }

    private double walkHeuristic(BlockPos a, BlockPos b) {
        int dx = Math.abs(a.getX() - b.getX());
        int dz = Math.abs(a.getZ() - b.getZ());
        return Math.max(dx, dz) + 0.414 * Math.min(dx, dz);
    }

    private List<BlockPos> reconstructWalkPath(Map<Long, Long> cameFrom, long endKey) {
        LinkedList<BlockPos> path = new LinkedList<>();
        long cur = endKey;
        while (cameFrom.containsKey(cur)) {
            path.addFirst(BlockPos.of(cur));
            cur = cameFrom.get(cur);
        }
        if (path.size() <= 2) return new ArrayList<>(path);
        List<BlockPos> result = new ArrayList<>();
        result.add(path.get(0));
        for (int i = 1; i < path.size() - 1; i++) {
            BlockPos prev = path.get(i - 1);
            BlockPos curr = path.get(i);
            BlockPos next = path.get(i + 1);
            if (curr.getX() - prev.getX() != next.getX() - curr.getX()
                    || curr.getZ() - prev.getZ() != next.getZ() - curr.getZ()
                    || curr.getY() != prev.getY()) {
                result.add(curr);
            }
        }
        result.add(path.getLast());
        return result;
    }

    private boolean isNearBoatableWater(Level level, BlockPos pos) {
        int waterCount = 0;
        for (int dx = -3; dx <= 3; dx++) {
            for (int dz = -3; dz <= 3; dz++) {
                boolean found = false;
                for (int dy = -3; dy <= 1 && !found; dy++) {
                    BlockPos check = pos.offset(dx, dy, dz);
                    if (hasWater(level.getBlockState(check))) found = true;
                }
                if (found) waterCount++;
            }
        }
        return waterCount >= 5;
    }

    private void tryPlaceAndEnterBoat(Minecraft mc, LocalPlayer player,
                                       Level level, int boatSlot) {
        player.getInventory().setSelectedSlot(boatSlot);
        player.setXRot(45.0f);
        mc.gameMode.useItem(player, InteractionHand.MAIN_HAND);
    }

    private void tryEnterNearbyBoat(Minecraft mc, LocalPlayer player, Level level) {
        if (!(level instanceof ClientLevel clientLevel)) return;
        for (Entity e : clientLevel.entitiesForRendering()) {
            if (e instanceof AbstractBoat && e.distanceToSqr(player) < 9.0) {
                mc.gameMode.interact(player, e, InteractionHand.MAIN_HAND);
                break;
            }
        }
    }

    private int findBoatSlot(LocalPlayer player) {
        for (int i = 0; i < 9; i++) {
            ItemStack stack = player.getInventory().getItem(i);
            if (isBoatItem(stack)) return i;
        }
        return -1;
    }

    private boolean isBoatItem(ItemStack stack) {
        if (stack.isEmpty()) return false;
        Identifier id = BuiltInRegistries.ITEM.getKey(stack.getItem());
        return id != null && (id.getPath().contains("boat") || id.getPath().contains("raft"));
    }

    private void steerWalking(Minecraft mc, LocalPlayer player,
                               double targetYaw, boolean jump) {
        player.setYRot((float) targetYaw);
        player.setYHeadRot((float) targetYaw);
        mc.options.keyUp.setDown(true);
        mc.options.keySprint.setDown(true);
        mc.options.keyJump.setDown(jump);
        mc.options.keyLeft.setDown(false);
        mc.options.keyRight.setDown(false);
        controllingKeys = true;
    }

    private void releaseKeys() {
        if (!controllingKeys) return;
        Minecraft mc = Minecraft.getInstance();
        mc.options.keyUp.setDown(false);
        mc.options.keyLeft.setDown(false);
        mc.options.keyRight.setDown(false);
        mc.options.keySprint.setDown(false);
        mc.options.keyJump.setDown(false);
        mc.options.keyShift.setDown(false);
        controllingKeys = false;
        smoothedYaw = Double.NaN;
    }

    public boolean isEnabled() { return enabled; }

    public void toggleEnabled() {
        enabled = !enabled;
        if (!enabled) {
            releaseKeys();
            statusText = "关闭";
            currentPath.clear();
            coarseGrid.clear();
            scanCounter = 0;
            consecutiveStuck = 0;
            isStuck = false;
            navMode = NavMode.BOAT;
            walkPath.clear();
            noWaterPathCount = 0;
            dismountTicks = 0;
            deadEndCells.clear();
            lastPathEndX = lastPathEndZ = Double.NaN;
            nearbyMonsterCount = 0;
            monsterScanCounter = 0;
        } else {
            statusText = "等待上船";
            navMode = NavMode.BOAT;
            noWaterPathCount = 0;
            dismountTicks = 0;
            deadEndCells.clear();
            lastPathEndX = lastPathEndZ = Double.NaN;
            nearbyMonsterCount = 0;
            monsterScanCounter = 0;
            Minecraft mc = Minecraft.getInstance();
            if (mc.player != null) {
                lastCheckX = mc.player.getX();
                lastCheckZ = mc.player.getZ();
            }
            stuckCheckCounter = 0;
            pathRecalcCounter = PATH_RECALC_INTERVAL;
        }
    }

    public void setEnabled(boolean enabled) {
        if (this.enabled == enabled) return;
        this.enabled = enabled;
        if (!enabled) {
            releaseKeys();
            statusText = "关闭";
            currentPath.clear();
            coarseGrid.clear();
            scanCounter = 0;
            consecutiveStuck = 0;
            isStuck = false;
            navMode = NavMode.BOAT;
            walkPath.clear();
            noWaterPathCount = 0;
            dismountTicks = 0;
            deadEndCells.clear();
            lastPathEndX = lastPathEndZ = Double.NaN;
            nearbyMonsterCount = 0;
            monsterScanCounter = 0;
        }
    }

    public void setTargetPos(int x, int z) {
        this.targetX = x;
        this.targetZ = z;
        this.hasTarget = true;
        currentPath.clear();
        coarseGrid.clear();
        deadEndCells.clear();
        lastPathEndX = lastPathEndZ = Double.NaN;
        pathRecalcCounter = PATH_RECALC_INTERVAL;
    }

    public void clearTargetPos() {
        this.hasTarget = false;
        currentPath.clear();
        coarseGrid.clear();
        deadEndCells.clear();
        lastPathEndX = lastPathEndZ = Double.NaN;
        pathRecalcCounter = PATH_RECALC_INTERVAL;
    }

    public boolean hasTargetPos() { return hasTarget; }
    public int getTargetX() { return targetX; }
    public int getTargetZ() { return targetZ; }

    public void setStopOnStructure(boolean stop) { this.stopOnStructure = stop; }
    public boolean isStopOnStructure() { return stopOnStructure; }

    public String getFormattedStatus() {
        if (!enabled) return "§c关闭";
        String base = (navMode == NavMode.WALKING ? "§e" : "§a") + statusText;
        if (stopOnStructure) {
            base += " §7[结构停]";
        }
        if (nearbyMonsterCount > 0) {
            base += String.format(" §c⚠%d怪 %s %.0fm",
                nearbyMonsterCount, nearestMonsterName, nearestMonsterDist);
        }
        return base;
    }
}
