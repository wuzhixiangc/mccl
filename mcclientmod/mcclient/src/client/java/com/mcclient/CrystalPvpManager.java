package com.mcclient;

import net.minecraft.client.Minecraft;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.boss.enderdragon.EndCrystal;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.item.enchantment.EnchantmentHelper;
import net.minecraft.world.item.enchantment.Enchantments;
import net.minecraft.world.inventory.ClickType;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.ServerExplosion;
import net.minecraft.network.protocol.game.ServerboundMovePlayerPacket;
import net.minecraft.network.protocol.game.ServerboundSetCarriedItemPacket;
import net.minecraft.core.registries.Registries;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.Vec3;

import net.minecraft.world.level.block.RespawnAnchorBlock;

import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;

public class CrystalPvpManager {
    private static CrystalPvpManager instance;

    public enum ExtremeMode {
        OFF("关闭"),
        BLINK_CRYSTAL("BlinkCrystal"),
        ANCHOR_RUSH("AnchorRush"),
        CHAOS_CYCLE("ChaosCycle"),
        DASH_CA("DashCA");

        private final String label;

        ExtremeMode(String label) {
            this.label = label;
        }

        public String label() {
            return label;
        }
    }

    private enum DashCaPayload {
        CRYSTAL,
        ANCHOR
    }

    private record StandCandidate(Vec3 position, double score) {}
    private record DashCaRoute(Vec3 actionPos, List<Vec3> path) {}
    private record CrystalCandidate(BlockPos pos, double score) {}
    private record AnchorCandidate(BlockPos pos, double score) {}
    private record DashCaPlan(BlockPos blockPos, Vec3 actionPos, List<Vec3> path) {}
    private record DashCaAttackPlan(BlockPos blockPos, Vec3 actionPos, List<Vec3> path, DashCaPayload payload, double score) {}

    private static final Set<Item> SWORDS = Set.of(
        Items.WOODEN_SWORD, Items.STONE_SWORD, Items.IRON_SWORD,
        Items.GOLDEN_SWORD, Items.DIAMOND_SWORD, Items.NETHERITE_SWORD
    );

    private static final double MELEE_RANGE = 3.0;
    private static final int MELEE_COOLDOWN = 2;
    private static final int POSITION_COOLDOWN = 5;
    private static final int ANCHOR_STEP_DELAY = 2;
    private static final int PEARL_COOLDOWN = 40;
    private static final int MAX_CRYSTAL_BASES = 20;
    private static final int MELEE_BREAK_DELAY = 5;
    private static final double DASH_CA_SERVER_SAFE_PACKET_STEP = 10.0;
    private static final double DASH_CA_SCRAMBLE_PACKET_STEP = 10.0;
    private static final double DASH_CA_ROLLBACK_DISTANCE = 1.25;
    private static final int DASH_CA_ROLLBACK_SAFE_TICKS = 100;
    private static final int DASH_CA_ACTION_SETTLE_TICKS = 2;
    private static final double DASH_CA_ACTION_REACH = 4.35;
    private static final double DASH_CA_PLAN_REACH = 4.35;
    private static final int DASH_CA_CRYSTAL_ROUTE_CHECKS = 6;
    private static final int DASH_CA_APPROACH_ROUTE_CHECKS = 4;
    private static final int DASH_CA_ANCHOR_CHECKS = 3;
    private static final int DASH_CA_ANCHOR_STAND_CHECKS = 8;
    private static final double DASH_CA_SCRAMBLE_MIN_JUMP_DISTANCE = 10.0;
    private static final String DEBUG_LOG_PATH = "/Users/wuzhixiang/mccl/.cursor/debug-b8d07d.log";
    private static final boolean PLACEMENT_DEBUG_ENABLED = true;

    private boolean enabled = false;
    private boolean autoPlace = true;
    private boolean autoBreak = true;
    private boolean autoAttack = true;
    private boolean autoObsidian = true;
    private boolean autoPosition = false;
    private boolean pearlPosition = false;
    private boolean autoAnchor = false;
    private boolean autoTotem = true;
    private boolean autoReplenish = true;
    private boolean hideExplosion = false;
    private boolean autoDefend = true;
    private boolean noKBMode = false;
    private boolean autoGapple = true;
    private boolean aggressive = false;
    private double gappleHealth = 10.0;
    private double placeRange = 4.5;
    private double breakRange = 4.5;
    private double targetRange = 10.0;
    private double minDamage = 4.0;
    private double maxSelfDamage = 14.0;
    private int placeDelay = 1;
    private int breakDelay = 0;
    private boolean antiSuicide = true;
    private boolean facePlace = true;
    private double facePlaceHealth = 8.0;

    private int placeTickCounter = 0;
    private int breakTickCounter = 0;
    private int obsidianTickCounter = 0;
    private int meleeTickCounter = 0;
    private int positionTickCounter = 0;
    private int meleeBreakDelay = 0;
    private int tickCount = 0;

    // Anchor state machine: 0=idle, 1=place shield, 2=place anchor, 3=charge, 4=detonate
    private int anchorState = 0;
    private int anchorTickCounter = 0;
    private BlockPos anchorTargetPos = null;
    private BlockPos anchorShieldPos = null;
    private int totemTickCounter = 0;
    private int replenishTickCounter = 0;
    private int defendTickCounter = 0;
    private int gappleTickCounter = 0;
    private ExtremeMode extremeMode = ExtremeMode.OFF;
    private int extremeTickCounter = 0;
    private int extremeOffsetIndex = 0;
    private int extremeBurstIndex = 0;
    private double dashCaSpeed = 10.0;
    private double dashCaAverageSpeed = 0.0;
    private int dashCaMinTravelTicks = 0;
    private boolean dashCaScramble = false;
    private int dashCaPhase = 0;
    private Vec3 dashCaOrigin = null;
    private Vec3 dashCaActionPos = null;
    private BlockPos dashCaBlockPos = null;
    private DashCaPayload dashCaPayload = null;
    private LivingEntity dashCaTarget = null;
    private List<Vec3> dashCaPath = List.of();
    private int dashCaPathIndex = 0;
    private int dashCaPathStartTick = 0;
    private int dashCaActionStep = 0;
    private float dashCaOldYaw = 0.0f;
    private float dashCaOldPitch = 0.0f;
    private int dashCaOldSlot = 0;
    private Vec3 dashCaLastSentPos = null;
    private int dashCaLastSentTick = -1000;
    private int dashCaRollbackSafeUntilTick = -1000;
    private int lastExtremeDebugTick = -1000;
    private int lastHeadRiskLogTick = -1000;

    // Track target movement for responsive repositioning
    private Vec3 lastTargetPos = null;
    // Anti-oscillation: remember recent teleport positions (origin + destination)
    private final List<Vec3> recentTeleportPositions = new ArrayList<>();
    private final List<Integer> recentTeleportTicks = new ArrayList<>();

    // Threat hotspot tracking: remember recent threat positions to detect repeated attacks
    private final List<Vec3> recentThreatPositions = new ArrayList<>();
    private final List<Integer> recentThreatTicks = new ArrayList<>();
    private List<Vec3> cachedHotspots = List.of();
    private boolean underSustainedAttack = false;

    // Cached enclosed check (rate-limited)
    private boolean cachedTargetEnclosed = false;
    private int enclosedCheckCounter = 0;

    // Auto-detect no-knockback targets (cross-tick detection)
    private int meleeHitCount = 0;
    private int noKBHitCount = 0;
    private boolean autoDetectedNoKB = false;
    private Entity lastMeleeTarget = null;
    private boolean pendingKBCheck = false;
    private double preHitTargetY = 0;
    private int pendingKBCheckTick = 0;

    // Anchor threat tracking: remember recent anchor positions to avoid teleporting near them
    private final List<Vec3> recentAnchorThreats = new ArrayList<>();
    private final List<Integer> recentAnchorTicks = new ArrayList<>();
    private final Map<BlockPos, Integer> failedAnchorAttempts = new HashMap<>();
    private final Map<BlockPos, Integer> failedAnchorUntilTicks = new HashMap<>();
    private final Map<BlockPos, Integer> failedDashCaStandUntilTicks = new HashMap<>();
    private final Map<BlockPos, Integer> failedDashCaActionUntilTicks = new HashMap<>();

    // Bedrock floor detection (cached)
    private boolean onBedrockFloor = false;
    private int bedrockFloorCheckCounter = 0;

    // Cached per-tick entity query results
    private LivingEntity cachedTarget = null;
    private List<EndCrystal> cachedCrystals = null;
    private List<Entity> cachedCollidableEntities = null;

    private CrystalPvpManager() {}

    public static CrystalPvpManager getInstance() {
        if (instance == null) instance = new CrystalPvpManager();
        return instance;
    }

    public void tick() {
        Minecraft mc = Minecraft.getInstance();
        if (mc.player == null || mc.level == null || mc.gameMode == null) return;

        tickCount++;
        pruneRecentTeleports();
        pruneRecentThreats();
        pruneRecentAnchorThreats();
        tickNoKBDetection();

        // Update hotspot cache every 4 ticks
        if (tickCount % 4 == 0) {
            cachedHotspots = computeHotspots();
            underSustainedAttack = recentThreatPositions.size() >= 3 && !cachedHotspots.isEmpty();
        }

        // Update bedrock floor detection periodically
        if (bedrockFloorCheckCounter <= 0 && mc.player != null) {
            onBedrockFloor = detectBedrockFloor(mc.player);
            bedrockFloorCheckCounter = 20;
        }
        if (bedrockFloorCheckCounter > 0) bedrockFloorCheckCounter--;

        if (autoTotem) tickAutoTotem(mc, mc.player);
        if (autoReplenish) tickAutoReplenish(mc, mc.player);
        if (autoGapple) tickAutoGapple(mc, mc.player);

        // While eating (golden apple), skip all combat phases to avoid slot switches
        // that would cancel the eating animation
        if (mc.player.isUsingItem()) return;

        if (extremeMode != ExtremeMode.OFF) {
            tickExtremeMode(mc, mc.player);
            return;
        }

        if (!enabled) {
            cachedTarget = null;
            cachedCrystals = null;
            cachedCollidableEntities = null;
            cachedTargetEnclosed = false;
            enclosedCheckCounter = 0;
            lastTargetPos = null;
            clearRecentTeleports();
            clearThreatTracking();
            recentAnchorThreats.clear();
            recentAnchorTicks.clear();
            meleeHitCount = 0;
            noKBHitCount = 0;
            autoDetectedNoKB = false;
            lastMeleeTarget = null;
            pendingKBCheck = false;
            return;
        }

        LocalPlayer player = mc.player;

        // Cache entity queries once per tick for all phases to reuse
        cachedTarget = findTarget(player);
        AABB crystalSearchBox = player.getBoundingBox().inflate(Math.max(breakRange, placeRange) + 2);
        cachedCrystals = player.level().getEntitiesOfClass(EndCrystal.class, crystalSearchBox, Entity::isAlive);

        AABB collidableSearchBox = player.getBoundingBox().inflate(Math.max(breakRange, placeRange) + 3);
        cachedCollidableEntities = player.level().getEntities((Entity) null, collidableSearchBox,
            e -> e.isAlive() && (e instanceof LivingEntity || e instanceof EndCrystal));

        LivingEntity target = cachedTarget;

        if (autoDefend) tickAutoDefend(mc, player);

        // Rate-limit enclosed check to every 10 ticks (expensive raycasting)
        if (enclosedCheckCounter <= 0 && target != null) {
            cachedTargetEnclosed = isTargetEnclosed(target, player);
            enclosedCheckCounter = 10;
        }
        if (enclosedCheckCounter > 0) enclosedCheckCounter--;
        boolean targetEnclosed = target != null && cachedTargetEnclosed;

        // Phase -1: auto-position
        // Emergency: if target is within 2.5 blocks, force reposition ignoring cooldown
        // (no room to place obsidian/crystal between player and enemy at this range)
        if (autoPosition && target != null) {
            boolean tooClose = player.distanceTo(target) < 2.5;
            // Under sustained attack, force reposition check more often
            if (tooClose || positionTickCounter <= 0 || underSustainedAttack) {
                boolean targetMoved = lastTargetPos != null
                    && target.position().distanceToSqr(lastTargetPos) > 2.25;
                Vec3 optPos;
                if (targetEnclosed) {
                    optPos = findMeleePosition(player, target);
                } else {
                    optPos = findOptimalPosition(player, target, targetMoved || tooClose || underSustainedAttack);
                    if (optPos == null && isEffectiveNoKB()) {
                        optPos = findNoKBPincerPosition(player, target);
                    }
                }
                if (optPos != null) {
                    boolean posOscillating = isOscillatingPosition(optPos);
                    if (posOscillating && underSustainedAttack) {
                        double curHsDmg = estimateHotspotDamage(player.position(), cachedHotspots);
                        double newHsDmg = estimateHotspotDamage(optPos, cachedHotspots);
                        if (newHsDmg < curHsDmg * 0.4) posOscillating = false;
                    }
                    if (!posOscillating) {
                        double dist = player.position().distanceTo(optPos);
                        if (pearlPosition) {
                            if (dist > 2.0 && dist <= 30.0 && findPearlSlot(player) != -1) {
                                recordTeleport(player.position(), optPos);
                                throwPearlToPosition(mc, player, optPos);
                                positionTickCounter = tooClose ? POSITION_COOLDOWN * 3 : PEARL_COOLDOWN;
                            }
                        } else {
                            if (dist > 1.0 && dist <= 6.0) {
                                recordTeleport(player.position(), optPos);
                                player.setPos(optPos.x, optPos.y, optPos.z);
                                int posCd = tooClose ? POSITION_COOLDOWN * 3 : POSITION_COOLDOWN;
                                positionTickCounter = underSustainedAttack ? Math.min(posCd, 2) : posCd;
                            }
                        }
                    }
                }
                lastTargetPos = target.position();
            }
        }
        if (positionTickCounter > 0) positionTickCounter--;

        // Phase -0.5: defensive obsidian if player is above nearby crystals
        if (autoObsidian && obsidianTickCounter <= 0) {
            tryDefensiveObsidian(mc, player);
        }

        // Phase -0.25: bedrock floor shield+crystal strategy
        if (onBedrockFloor && autoObsidian && target != null && !targetEnclosed) {
            tryBedrockFloorStrategy(mc, player, target);
        }

        // Phase 0: melee attack with cooldown
        boolean effectiveNoKB = isEffectiveNoKB();
        boolean didMeleeAttack = false;
        if (autoAttack && meleeTickCounter <= 0 && target != null) {
            didMeleeAttack = tryMeleeAttack(mc, player, target, targetEnclosed);
            if (didMeleeAttack) {
                meleeTickCounter = MELEE_COOLDOWN;
                meleeBreakDelay = effectiveNoKB ? 0 : MELEE_BREAK_DELAY;
            }
        }
        if (meleeTickCounter > 0) meleeTickCounter--;
        if (meleeBreakDelay > 0) meleeBreakDelay--;

        // When target is fully enclosed, skip explosive phases and only melee
        if (targetEnclosed) {
            if (breakTickCounter > 0) breakTickCounter--;
            if (placeTickCounter > 0) placeTickCounter--;
            if (obsidianTickCounter > 0) obsidianTickCounter--;
            return;
        }

        // Phase 1: break existing crystals (delayed after melee to preserve sword knockback,
        // but no delay needed when target doesn't take knockback)
        if (autoBreak && breakTickCounter <= 0 && (aggressive || !didMeleeAttack) && (aggressive || effectiveNoKB || meleeBreakDelay <= 0)) {
            EndCrystal crystal = findBestCrystalToBreak(player, target);
            if (crystal != null) {
                mc.gameMode.attack(player, crystal);
                player.swing(InteractionHand.MAIN_HAND);
                breakTickCounter = aggressive ? 0 : breakDelay;
            }
        }
        if (breakTickCounter > 0) breakTickCounter--;

        // Phase 2: place crystals on existing obsidian/bedrock
        boolean placedCrystal = false;
        if (autoPlace && placeTickCounter <= 0 && target != null) {
            BlockPos bestPos = findBestPlacePosition(player, target);
            if (bestPos != null) {
                placeCrystalAt(mc, player, bestPos);
                if (autoBreak) {
                    breakCrystalNearPlacedBase(mc, player, target, bestPos);
                }
                placedCrystal = true;
            }
        }
        if (placeTickCounter > 0) placeTickCounter--;

        // Phase 3: proactively place obsidian below target
        if (autoObsidian && obsidianTickCounter <= 0 && target != null && !placedCrystal) {
            tryPlaceObsidian(mc, player, target);
        }
        if (obsidianTickCounter > 0) obsidianTickCounter--;

        // Phase 4: respawn anchor attack (place shield -> place anchor -> charge -> detonate)
        if (autoAnchor && target != null) {
            tickAnchor(mc, player, target);
        }
    }

    private void placeCrystalAt(Minecraft mc, LocalPlayer player, BlockPos bestPos) {
        InteractionHand hand = getCrystalHand(player);
        if (hand == null) return;

        if (hand == InteractionHand.MAIN_HAND) {
            int slot = findCrystalSlot(player);
            if (slot != -1) {
                selectHotbarSlot(player, slot);
            }
        }

        Vec3 hitVec = new Vec3(bestPos.getX() + 0.5, bestPos.getY() + 1.0, bestPos.getZ() + 0.5);
        BlockHitResult hit = new BlockHitResult(hitVec, Direction.UP, bestPos, false);
        mc.gameMode.useItemOn(player, hand, hit);
        player.swing(hand);
        placeTickCounter = placeDelay;
    }

    private void breakCrystalNearPlacedBase(Minecraft mc, LocalPlayer player, LivingEntity target, BlockPos basePos) {
        EndCrystal best = null;
        double bestDistance = Double.MAX_VALUE;
        Vec3 expectedCrystalPos = new Vec3(basePos.getX() + 0.5, basePos.getY() + 1.0, basePos.getZ() + 0.5);
        AABB searchBox = new AABB(expectedCrystalPos, expectedCrystalPos).inflate(2.0);
        for (EndCrystal crystal : player.level().getEntitiesOfClass(EndCrystal.class, searchBox, Entity::isAlive)) {
            if (player.distanceTo(crystal) > breakRange) continue;
            double selfDamage = calculateDamage(crystal.position(), player);
            if (antiSuicide && selfDamage >= player.getHealth() + player.getAbsorptionAmount()) continue;
            if (selfDamage > maxSelfDamage) continue;
            if (!aggressive && target != null) {
                double targetDamage = calculateDamage(crystal.position(), target);
                double effectiveMinDmg = (facePlace && target.getHealth() <= facePlaceHealth) ? 1.5 : minDamage;
                if (targetDamage < effectiveMinDmg) continue;
            }
            double distance = crystal.position().distanceToSqr(expectedCrystalPos);
            if (distance < bestDistance) {
                bestDistance = distance;
                best = crystal;
            }
        }
        if (best != null) {
            mc.gameMode.attack(player, best);
            player.swing(InteractionHand.MAIN_HAND);
            breakTickCounter = aggressive ? 0 : breakDelay;
        }
    }

    /**
     * Proactively place obsidian below/near target for optimal crystal damage.
     * Prefers positions between the player and target for ideal attack angle.
     */
    private void tryPlaceObsidian(Minecraft mc, LocalPlayer player, LivingEntity target) {
        int obsidianSlot = findObsidianSlot(player);
        if (obsidianSlot == -1) return;

        BlockPos targetPos = target.blockPosition();
        int range = (int) Math.ceil(placeRange);
        double placeRangeSq = placeRange * placeRange;
        Vec3 playerPos = player.position();
        Vec3 targetVec = target.position();
        boolean effectiveNoKB = isEffectiveNoKB();

        BlockPos bestPos = null;
        Direction bestFace = null;
        double bestScore = Double.NEGATIVE_INFINITY;

        int yMin = effectiveNoKB ? -3 : -3;
        int yMax = effectiveNoKB ? 1 : 0;

        for (int x = -range; x <= range; x++) {
            for (int z = -range; z <= range; z++) {
                if (x * x + z * z > (range + 1) * (range + 1)) continue;
                for (int y = yMin; y <= yMax; y++) {
                    BlockPos pos = targetPos.offset(x, y, z);

                    if (!canPlaceObsidianAt(pos, player)) continue;

                    Vec3 blockCenter = Vec3.atCenterOf(pos);
                    if (playerPos.distanceToSqr(blockCenter) > placeRangeSq) continue;

                    Vec3 explosionPos = new Vec3(pos.getX() + 0.5, pos.getY() + 1.0, pos.getZ() + 0.5);
                    double targetDamage = calculateDamage(explosionPos, target);
                    double distToPlayer = playerPos.distanceTo(explosionPos);
                    boolean playerBehindObs = player.blockPosition().getY() == pos.getY();
                    double selfDamage = estimateSelfDamage(distToPlayer, playerBehindObs);

                    if (antiSuicide && selfDamage >= player.getHealth() + player.getAbsorptionAmount()) continue;
                    if (selfDamage > maxSelfDamage) continue;

                    double effectiveMinDmg = (facePlace && target.getHealth() <= facePlaceHealth) ? 1.5 : minDamage;
                    if (targetDamage < effectiveMinDmg) continue;

                    Direction face = findPlaceFace(pos, player);
                    if (face == null) continue;

                    double horizontalDist = Math.sqrt(
                        Math.pow(pos.getX() + 0.5 - target.getX(), 2) +
                        Math.pow(pos.getZ() + 0.5 - target.getZ(), 2));
                    double belowBonus = (pos.getY() < targetPos.getY()) ? 5.0 : 0.0;
                    double directlyBelowBonus = (pos.getY() == targetPos.getY() - 1 && horizontalDist < 1.0) ? 8.0 : 0.0;
                    double proximityBonus = Math.max(0, 3.0 - horizontalDist);

                    double noKBBonus = 0;
                    if (effectiveNoKB) {
                        if (pos.getY() == targetPos.getY() - 1 || pos.getY() == targetPos.getY()) {
                            noKBBonus = 8.0;
                        }
                        if (horizontalDist < 2.0) {
                            noKBBonus += 12.0;
                            noKBBonus += Math.max(0, 1.5 - horizontalDist) * 6.0;
                        }
                    }

                    double bedrockShieldBonus = 0;
                    if (onBedrockFloor) {
                        Vec3 toTarget = targetVec.subtract(playerPos).normalize();
                        Vec3 toBlock = blockCenter.subtract(playerPos).normalize();
                        double dot = toTarget.x * toBlock.x + toTarget.z * toBlock.z;
                        if (dot > 0.5) {
                            double distFromPlayer = playerPos.distanceTo(blockCenter);
                            if (distFromPlayer >= 1.0 && distFromPlayer <= 3.0) {
                                bedrockShieldBonus = 10.0 + dot * 5.0;
                            }
                        }
                    }

                    // Angle bonus: prefer placing obsidian between the player and target
                    double bpX = playerPos.x - blockCenter.x;
                    double bpZ = playerPos.z - blockCenter.z;
                    double btX = targetVec.x - blockCenter.x;
                    double btZ = targetVec.z - blockCenter.z;
                    double bpLen = Math.sqrt(bpX * bpX + bpZ * bpZ);
                    double btLen = Math.sqrt(btX * btX + btZ * btZ);
                    double angleBonus = 0;
                    if (bpLen > 0.1 && btLen > 0.1) {
                        double dot = (bpX * btX + bpZ * btZ) / (bpLen * btLen);
                        angleBonus = (1.0 - dot) * 3.0;
                    }

                    double clearance = blockEntityClearance(pos, player, target);
                    if (clearance < 0.3) continue;
                    double clearanceBonus = Math.min(clearance, 2.0) * 2.5;

                    double score = targetDamage - selfDamage * 0.5 + belowBonus + directlyBelowBonus
                        + proximityBonus + angleBonus + clearanceBonus + noKBBonus + bedrockShieldBonus;
                    if (score > bestScore) {
                        bestScore = score;
                        bestPos = pos;
                        bestFace = face;
                    }
                }
            }
        }

        if (bestPos != null && bestFace != null) {
            if (!isBlockEntityFree(bestPos, player.level())) return;

            int currentSlot = player.getInventory().getSelectedSlot();
            if (obsidianSlot != currentSlot) {
                selectHotbarSlot(player, obsidianSlot);
            }

            BlockPos neighborPos = bestPos.relative(bestFace);
            Direction clickFace = bestFace.getOpposite();
            Vec3 hitVec = Vec3.atCenterOf(neighborPos).add(
                clickFace.getStepX() * 0.5, clickFace.getStepY() * 0.5, clickFace.getStepZ() * 0.5);
            BlockHitResult hit = new BlockHitResult(hitVec, clickFace, neighborPos, false);
            mc.gameMode.useItemOn(player, InteractionHand.MAIN_HAND, hit);
            player.swing(InteractionHand.MAIN_HAND);
            obsidianTickCounter = 2;
        }
    }

    private void tryDefensiveObsidian(Minecraft mc, LocalPlayer player) {
        int obsidianSlot = findObsidianSlot(player);
        if (obsidianSlot == -1) return;

        int placedCount = 0;
        int maxPlacements = underSustainedAttack ? 2 : 1;

        // Shield against hotspots first (proactive protection toward repeated-attack zones)
        if (underSustainedAttack) {
            for (Vec3 hs : cachedHotspots) {
                if (placedCount >= maxPlacements) break;
                if (player.position().distanceTo(hs) > breakRange + 2) continue;
                int hsY = BlockPos.containing(hs).getY();
                if (player.getY() <= hsY) continue;

                BlockPos shieldPos = findDefensiveShieldPos(player, hs);
                if (shieldPos != null && placeBlockAt(mc, player, shieldPos, obsidianSlot)) {
                    placedCount++;
                }
            }
        }

        if (placedCount >= maxPlacements) {
            obsidianTickCounter = 2;
            return;
        }

        List<EndCrystal> crystals = cachedCrystals;
        if (crystals == null) {
            AABB searchBox = player.getBoundingBox().inflate(breakRange + 1);
            crystals = player.level().getEntitiesOfClass(EndCrystal.class, searchBox, Entity::isAlive);
        }

        for (EndCrystal crystal : crystals) {
            if (placedCount >= maxPlacements) break;
            if (player.getY() <= crystal.getY()) continue;
            if (player.distanceTo(crystal) > breakRange + 1) continue;

            BlockPos shieldPos = findDefensiveShieldPos(player, crystal.position());
            if (shieldPos != null && placeBlockAt(mc, player, shieldPos, obsidianSlot)) {
                placedCount++;
            }
        }

        if (placedCount > 0) {
            obsidianTickCounter = 2;
        }
    }

    private BlockPos findDefensiveShieldPos(LocalPlayer player, Vec3 crystalPos) {
        var level = player.level();
        Vec3 playerPos = player.position();
        BlockPos playerBlock = player.blockPosition();
        Vec3 dir = playerPos.subtract(crystalPos).normalize();

        for (double t = 1.0; t <= 5.0; t += 0.5) {
            BlockPos centerPos = BlockPos.containing(crystalPos.add(dir.scale(t)));
            for (int dy = 0; dy <= 2; dy++) {
                for (int sign = (dy == 0 ? 1 : -1); sign <= 1; sign += 2) {
                    BlockPos pos = (dy == 0) ? centerPos : centerPos.offset(0, dy * sign, 0);

                    if (!level.getBlockState(pos).getCollisionShape(level, pos).isEmpty()) continue;
                    if (!isBlockEntityFree(pos, level)) continue;
                    if (pos.equals(playerBlock) || pos.equals(playerBlock.above())) continue;
                    if (findPlaceFace(pos, player) == null) continue;
                    if (playerPos.distanceTo(Vec3.atCenterOf(pos)) > placeRange) continue;

                    return pos;
                }
            }
        }

        BlockPos crystalBlock = BlockPos.containing(crystalPos);
        for (Direction hDir : Direction.Plane.HORIZONTAL) {
            for (int dy = -2; dy <= 2; dy++) {
                BlockPos pos = crystalBlock.relative(hDir).offset(0, dy, 0);
                if (pos.getY() >= playerBlock.getY()) continue;
                if (!level.getBlockState(pos).getCollisionShape(level, pos).isEmpty()) continue;
                if (!isBlockEntityFree(pos, level)) continue;
                if (pos.equals(playerBlock) || pos.equals(playerBlock.above())) continue;
                if (findPlaceFace(pos, player) == null) continue;
                if (playerPos.distanceTo(Vec3.atCenterOf(pos)) > placeRange) continue;
                return pos;
            }
        }

        return null;
    }

    // ====== Auto Defend ======

    /**
     * Scan for dangerous nearby threats (end crystals, charged respawn anchors).
     * Rate-limited to every 4 ticks, but runs every tick if very close to a threat.
     * Only teleports when the safe position is significantly better than current.
     */
    private void tickAutoDefend(Minecraft mc, LocalPlayer player) {
        if (defendTickCounter > 0) {
            defendTickCounter--;
            return;
        }

        double playerHealth = player.getHealth() + player.getAbsorptionAmount();

        Vec3 worstThreatPos = null;
        double worstDamage = 0;
        double closestThreatDist = Double.MAX_VALUE;
        boolean threatIsAnchor = false;

        List<EndCrystal> crystals = cachedCrystals;
        if (crystals == null) {
            AABB searchBox = player.getBoundingBox().inflate(12);
            crystals = player.level().getEntitiesOfClass(EndCrystal.class, searchBox, Entity::isAlive);
        }
        for (EndCrystal crystal : crystals) {
            double dist = player.distanceTo(crystal);
            if (dist >= 12.0) continue;
            boolean shielded = player.getY() <= crystal.getY();
            double dmg = estimateSelfDamage(dist, shielded);
            if (dist < closestThreatDist) closestThreatDist = dist;
            if (dmg > worstDamage) {
                worstDamage = dmg;
                worstThreatPos = crystal.position();
                threatIsAnchor = false;
            }
        }

        int anchorScanRange = 4;
        BlockPos playerBlock = player.blockPosition();
        for (int x = -anchorScanRange; x <= anchorScanRange; x++) {
            for (int z = -anchorScanRange; z <= anchorScanRange; z++) {
                if (x * x + z * z > (anchorScanRange + 1) * (anchorScanRange + 1)) continue;
                for (int y = -3; y <= 3; y++) {
                    BlockPos bp = playerBlock.offset(x, y, z);
                    var state = player.level().getBlockState(bp);
                    if (!state.is(Blocks.RESPAWN_ANCHOR)) continue;
                    int charge = state.getValue(RespawnAnchorBlock.CHARGE);
                    if (charge <= 0) continue;
                    var dimension = player.level().dimension();
                    boolean willExplode = dimension != net.minecraft.world.level.Level.NETHER;
                    if (!willExplode) continue;

                    Vec3 anchorCenter = Vec3.atCenterOf(bp);
                    double dist = player.position().distanceTo(anchorCenter);
                    if (dist < closestThreatDist) closestThreatDist = dist;
                    double dmg = estimateSelfDamage(dist, false);
                    if (dmg > worstDamage) {
                        worstDamage = dmg;
                        worstThreatPos = anchorCenter;
                        threatIsAnchor = true;
                    }
                }
            }
        }

        // Record significant threats for hotspot tracking
        if (worstThreatPos != null && worstDamage > 3.0) {
            recordThreat(worstThreatPos);
            if (threatIsAnchor) {
                recordAnchorThreat(worstThreatPos);
            }
        }

        // Skip rate-limiting if a threat is very close (< 3 blocks)
        boolean urgent = closestThreatDist < 3.0;
        boolean critical = closestThreatDist < 2.0;
        if (!urgent && !underSustainedAttack && tickCount % 4 != 0) return;

        // Lower threshold when threat is close: any significant damage triggers defense
        double dangerThreshold = urgent
            ? Math.min(playerHealth * 0.25, 6.0)
            : Math.min(playerHealth * 0.5, maxSelfDamage);

        if (worstDamage < dangerThreshold || worstThreatPos == null) return;

        // For crystal threats at safe distance: try obsidian shield first
        // Skip shield attempt when threat is critical (< 2 blocks) — no room to place
        // For anchor threats: skip obsidian — anchors explode omnidirectionally
        if (!threatIsAnchor && !critical) {
            int obsSlot = findObsidianSlot(player);
            if (obsSlot != -1) {
                BlockPos shieldPos = findDefensiveShieldPos(player, worstThreatPos);
                if (shieldPos != null) {
                    placeBlockAt(mc, player, shieldPos, obsSlot);
                    defendTickCounter = 4;
                    return;
                }
            }
        }

        Vec3 safePos = findSafePosition(player, worstThreatPos, worstDamage);
        if (safePos != null) {
            double distToSafe = player.position().distanceTo(safePos);
            double minTpDist = critical ? 0.5 : 1.5;
            boolean oscillating = critical ? false
                : (threatIsAnchor ? isOscillatingPositionWide(safePos) : isOscillatingPosition(safePos));

            // Under sustained attack: allow oscillating if new pos is significantly safer
            if (oscillating && underSustainedAttack) {
                double currentHsDmg = estimateHotspotDamage(player.position(), cachedHotspots);
                double newHsDmg = estimateHotspotDamage(safePos, cachedHotspots);
                if (newHsDmg < currentHsDmg * 0.4) {
                    oscillating = false;
                }
            }

            if (distToSafe > minTpDist && !oscillating) {
                recordTeleport(player.position(), safePos);
                if (pearlPosition && distToSafe > 3.0 && findPearlSlot(player) != -1) {
                    throwPearlToPosition(mc, player, safePos);
                    defendTickCounter = PEARL_COOLDOWN;
                } else {
                    player.setPos(safePos.x, safePos.y, safePos.z);
                    // Adaptive cooldown: react faster under sustained attack
                    int baseCooldown = critical ? 5 : 15;
                    defendTickCounter = underSustainedAttack ? Math.min(baseCooldown, 3) : baseCooldown;
                }
            }
        } else if (critical) {
            List<Vec3> allThreats = collectAllThreats(player);
            Vec3 bestEscape = null;
            double bestEscapeScore = Double.NEGATIVE_INFINITY;

            for (int angle = 0; angle < 360; angle += 30) {
                double rad = Math.toRadians(angle);
                double escapeDist = 4.0;
                Vec3 dir = new Vec3(-Math.sin(rad), 0, Math.cos(rad));
                Vec3 escapeTarget = player.position().add(dir.scale(escapeDist));
                BlockPos escapeBlock = BlockPos.containing(escapeTarget);
                for (int dy = -3; dy <= 3; dy++) {
                    BlockPos landPos = escapeBlock.offset(0, dy, 0);
                    if (!canStandAt(landPos, player)) continue;
                    Vec3 landVec = new Vec3(landPos.getX() + 0.5, landPos.getY(), landPos.getZ() + 0.5);
                    double dmgAtLand = evaluateAllThreatsDamage(landVec, allThreats);
                    double distFromThreats = 0;
                    for (Vec3 t : allThreats) distFromThreats += landVec.distanceTo(t);
                    double score = -dmgAtLand * 5.0 + distFromThreats;
                    if (score > bestEscapeScore) {
                        bestEscapeScore = score;
                        bestEscape = landVec;
                    }
                    break;
                }
            }

            if (bestEscape != null) {
                double dmgAtEscape = evaluateAllThreatsDamage(bestEscape, allThreats);
                double dmgNow = evaluateAllThreatsDamage(player.position(), allThreats);
                if (dmgAtEscape < dmgNow * 0.7) {
                    recordTeleport(player.position(), bestEscape);
                    if (pearlPosition && findPearlSlot(player) != -1) {
                        throwPearlToPosition(mc, player, bestEscape);
                        defendTickCounter = PEARL_COOLDOWN;
                    } else {
                        player.setPos(bestEscape.x, bestEscape.y, bestEscape.z);
                        defendTickCounter = underSustainedAttack ? 2 : 5;
                    }
                }
            }
        }
    }

    /**
     * Find a safe position away from a threat.
     * Evaluates ALL nearby threats at each candidate position, not just the primary one.
     * Only returns a position if it reduces total damage significantly.
     * When hotspots exist, also penalizes positions near known repeated-attack zones.
     */
    private Vec3 findSafePosition(LocalPlayer player, Vec3 threatPos, double currentDamage) {
        Vec3 bestPos = null;
        double bestScore = Double.NEGATIVE_INFINITY;
        int threatY = BlockPos.containing(threatPos).getY();

        Vec3 playerPos = player.position();
        double threatDist = playerPos.distanceTo(threatPos);
        Vec3 awayDir = playerPos.subtract(threatPos).normalize();

        List<Vec3> allThreats = collectAllThreats(player);

        double scanOffset = underSustainedAttack ? 6.0 : 4.0;
        Vec3 scanCenter = playerPos.add(awayDir.scale(scanOffset));
        BlockPos centerBlock = BlockPos.containing(scanCenter);

        double maxDist = pearlPosition ? 10.0 : 6.0;
        double minDist = threatDist < 2.0 ? 0.5 : 1.5;

        List<Vec3> hotspots = cachedHotspots;

        double currentTotalDamage = evaluateAllThreatsDamage(playerPos, allThreats);

        for (int pass = 0; pass < 2; pass++) {
            int radius = (pass == 0) ? 8 : 12;
            int yRange = (pass == 0) ? 5 : 8;
            for (int x = -radius; x <= radius; x++) {
                for (int z = -radius; z <= radius; z++) {
                    if (x * x + z * z > radius * radius) continue;
                    for (int y = -yRange; y <= yRange; y++) {
                        BlockPos pos = centerBlock.offset(x, y, z);
                        if (!canStandAt(pos, player)) continue;

                        Vec3 standVec = new Vec3(pos.getX() + 0.5, pos.getY(), pos.getZ() + 0.5);
                        double distFromCurrent = playerPos.distanceTo(standVec);
                        if (distFromCurrent > maxDist || distFromCurrent < minDist) continue;

                        double totalDamageAtPos = evaluateAllThreatsDamage(standVec, allThreats);

                        if (totalDamageAtPos > currentTotalDamage * 0.5) continue;

                        double hotspotPenalty = 0;
                        if (!hotspots.isEmpty()) {
                            double hsDmg = estimateHotspotDamage(standVec, hotspots);
                            hotspotPenalty = hsDmg * 2.5;
                        }

                        double anchorPenalty = computeAnchorProximityPenalty(player, standVec);

                        double safeDamageBonus = totalDamageAtPos < 2.0 ? 10.0 : 0;
                        double yBonus = 0;
                        if (pos.getY() == threatY) yBonus = 6.0;
                        else if (pos.getY() < threatY) yBonus = 4.0;
                        else yBonus = -15.0;

                        double score = -totalDamageAtPos * 3.0 - distFromCurrent * 0.5
                            + yBonus + safeDamageBonus - hotspotPenalty - anchorPenalty;
                        if (score > bestScore) {
                            bestScore = score;
                            bestPos = standVec;
                        }
                    }
                }
            }
            if (bestPos != null) break;
        }
        return bestPos;
    }

    private List<Vec3> collectAllThreats(LocalPlayer player) {
        List<Vec3> threats = new ArrayList<>();

        List<EndCrystal> crystals = cachedCrystals;
        if (crystals == null) {
            AABB searchBox = player.getBoundingBox().inflate(14);
            crystals = player.level().getEntitiesOfClass(EndCrystal.class, searchBox, Entity::isAlive);
        }
        for (EndCrystal crystal : crystals) {
            if (player.distanceTo(crystal) < 14.0) {
                threats.add(crystal.position());
            }
        }

        int anchorScanRange = 6;
        BlockPos playerBlock = player.blockPosition();
        for (int x = -anchorScanRange; x <= anchorScanRange; x++) {
            for (int z = -anchorScanRange; z <= anchorScanRange; z++) {
                if (x * x + z * z > (anchorScanRange + 1) * (anchorScanRange + 1)) continue;
                for (int y = -4; y <= 4; y++) {
                    BlockPos bp = playerBlock.offset(x, y, z);
                    var state = player.level().getBlockState(bp);
                    if (!state.is(Blocks.RESPAWN_ANCHOR)) continue;
                    int charge = state.getValue(RespawnAnchorBlock.CHARGE);
                    if (charge <= 0) continue;
                    var dimension = player.level().dimension();
                    if (dimension == net.minecraft.world.level.Level.NETHER) continue;
                    threats.add(Vec3.atCenterOf(bp));
                }
            }
        }
        return threats;
    }

    private double evaluateAllThreatsDamage(Vec3 position, List<Vec3> threats) {
        double worstDamage = 0;
        for (Vec3 threat : threats) {
            double dist = position.distanceTo(threat);
            int threatY = BlockPos.containing(threat).getY();
            boolean shielded = position.y <= threatY;
            double dmg = estimateSelfDamage(dist, shielded);
            if (dmg > worstDamage) {
                worstDamage = dmg;
            }
        }
        return worstDamage;
    }

    private boolean canPlaceObsidianAt(BlockPos pos, LocalPlayer player) {
        var level = player.level();
        if (!level.getBlockState(pos).getCollisionShape(level, pos).isEmpty()) return false;
        if (!level.getBlockState(pos.above()).getCollisionShape(level, pos.above()).isEmpty()) return false;
        if (!level.getBlockState(pos.above(2)).getCollisionShape(level, pos.above(2)).isEmpty()) return false;
        if (!isBlockEntityFree(pos, level)) return false;
        return findPlaceFace(pos, player) != null;
    }

    private Direction findPlaceFace(BlockPos pos, LocalPlayer player) {
        var level = player.level();
        if (!level.getBlockState(pos.below()).getCollisionShape(level, pos.below()).isEmpty()) return Direction.DOWN;
        for (Direction dir : new Direction[]{Direction.NORTH, Direction.SOUTH, Direction.EAST, Direction.WEST}) {
            BlockPos adj = pos.relative(dir);
            if (!level.getBlockState(adj).getCollisionShape(level, adj).isEmpty()) return dir;
        }
        BlockPos above = pos.above();
        if (!level.getBlockState(above).getCollisionShape(level, above).isEmpty()) return Direction.UP;
        return null;
    }

    private int findObsidianSlot(LocalPlayer player) {
        for (int i = 0; i < 9; i++) {
            if (player.getInventory().getItem(i).is(Items.OBSIDIAN)) {
                return i;
            }
        }
        return -1;
    }

    /**
     * Find optimal player position with angle-aware scoring.
     * Favors positions where the player is on the OPPOSITE side of the crystal base
     * from the target, creating the ideal setup: Player ← Obsidian ← Crystal → Target.
     * The obsidian naturally shields the player while the target takes full damage.
     *
     * @param targetMoved if true, bypasses the "already good enough" check
     */
    private Vec3 findOptimalPosition(LocalPlayer player, LivingEntity target, boolean targetMoved) {
        int range = (int) Math.ceil(placeRange);
        BlockPos targetPos = target.blockPosition();
        var level = player.level();
        Vec3 targetVec = target.position();

        List<BlockPos> crystalBases = new ArrayList<>();
        int scanRange = range + 2;
        for (int x = -scanRange; x <= scanRange; x++) {
            for (int z = -scanRange; z <= scanRange; z++) {
                if (x * x + z * z > (scanRange + 1) * (scanRange + 1)) continue;
                for (int y = -5; y <= 5; y++) {
                    BlockPos pos = targetPos.offset(x, y, z);
                    var state = level.getBlockState(pos);
                    if (state.is(Blocks.OBSIDIAN) || state.is(Blocks.BEDROCK)) {
                        BlockPos a1 = pos.above();
                        BlockPos a2 = pos.above(2);
                        if (level.getBlockState(a1).getCollisionShape(level, a1).isEmpty()
                                && level.getBlockState(a2).getCollisionShape(level, a2).isEmpty()) {
                            crystalBases.add(pos);
                        }
                    }
                }
            }
        }

        if (crystalBases.isEmpty()) {
            BlockPos belowTarget = targetPos.below();
            if (level.getBlockState(belowTarget).getCollisionShape(level, belowTarget).isEmpty()
                    && findPlaceFace(belowTarget, player) != null) {
                crystalBases.add(belowTarget);
            }
        }
        if (crystalBases.isEmpty()) return null;

        if (crystalBases.size() > MAX_CRYSTAL_BASES) {
            crystalBases.sort(Comparator.comparingDouble(b ->
                b.distToCenterSqr(targetVec.x, targetVec.y, targetVec.z)));
            crystalBases = crystalBases.subList(0, MAX_CRYSTAL_BASES);
        }

        double currentScore = scorePosition(player.blockPosition(), player, target, crystalBases);

        Vec3 bestPos = null;
        double bestScore = Double.NEGATIVE_INFINITY;

        int searchRange = range + 1;
        for (int x = -searchRange; x <= searchRange; x++) {
            for (int z = -searchRange; z <= searchRange; z++) {
                if (x * x + z * z > (searchRange + 1) * (searchRange + 1)) continue;
                for (int y = -5; y <= 5; y++) {
                    BlockPos standBlock = targetPos.offset(x, y, z);
                    if (!canStandAt(standBlock, player)) continue;

                    Vec3 standVec = new Vec3(standBlock.getX() + 0.5, standBlock.getY(), standBlock.getZ() + 0.5);
                    double distToTarget = standVec.distanceTo(targetVec);
                    if (distToTarget > placeRange + 2 || distToTarget < 2.0) continue;

                    double distFromCurrent = player.position().distanceTo(standVec);
                    double maxMoveDist = pearlPosition ? 30.0 : 6.0;
                    if (distFromCurrent > maxMoveDist) continue;

                    double bestNet = Double.NEGATIVE_INFINITY;
                    boolean anyBaseAbove = false;
                    for (BlockPos base : crystalBases) {
                        Vec3 explPos = new Vec3(base.getX() + 0.5, base.getY() + 1.0, base.getZ() + 0.5);
                        double distToExplSq = standVec.distanceToSqr(explPos);
                        if (distToExplSq > (placeRange + 1) * (placeRange + 1)) continue;

                        double tDmg = calculateDamage(explPos, target);
                        double distToExpl = Math.sqrt(distToExplSq);

                        boolean shielded = standBlock.getY() <= base.getY();
                        int heightDiff = standBlock.getY() - base.getY();
                        double selfDmg = estimateSelfDamage(distToExpl, shielded);

                        double abovePenalty = heightDiff <= 0 ? 0.0 : (heightDiff == 1 ? 12.0 : 20.0);
                        double sameYBonus = (standBlock.getY() == base.getY()) ? 8.0 : 0.0;
                        double belowBonus = (standBlock.getY() < base.getY()) ? 4.0 : 0.0;

                        // Angle bonus: reward standing on the opposite side of the base from the target
                        // dot(base→player, base→target) = -1 means opposite sides (ideal shielded angle)
                        Vec3 baseCenter = new Vec3(base.getX() + 0.5, base.getY() + 0.5, base.getZ() + 0.5);
                        double bpX = standVec.x - baseCenter.x;
                        double bpZ = standVec.z - baseCenter.z;
                        double btX = targetVec.x - baseCenter.x;
                        double btZ = targetVec.z - baseCenter.z;
                        double bpLen = Math.sqrt(bpX * bpX + bpZ * bpZ);
                        double btLen = Math.sqrt(btX * btX + btZ * btZ);
                        double angleBonus = 0;
                        if (bpLen > 0.1 && btLen > 0.1) {
                            double dot = (bpX * btX + bpZ * btZ) / (bpLen * btLen);
                            // dot ranges [-1, 1]; -1 = opposite (best), +1 = same side (worst)
                            // Map to bonus: opposite side = +8, perpendicular = +4, same side = 0
                            angleBonus = (1.0 - dot) * 4.0;
                        }

                        double net = tDmg - selfDmg * 2.0 - abovePenalty + sameYBonus + belowBonus + angleBonus;
                        if (heightDiff > 0 && distToExpl < 4.0) anyBaseAbove = true;
                        if (net > bestNet) bestNet = net;
                    }

                    if (anyBaseAbove) continue;
                    if (bestNet < 2.0) continue;

                    boolean effectiveNoKBLocal = isEffectiveNoKB();
                    double meleeProxBonus = 0;
                    if (effectiveNoKBLocal && distToTarget <= MELEE_RANGE) {
                        meleeProxBonus = 3.0;
                    }

                    double noKBPositionBonus = 0;
                    if (effectiveNoKBLocal) {
                        if (standBlock.getY() == target.blockPosition().getY()) {
                            noKBPositionBonus += 10.0;
                        }
                        if (hasSolidBlockBetween(player.level(), standVec, targetVec, standBlock.getY())) {
                            noKBPositionBonus += 8.0;
                        }
                    }

                    double bedrockFloorBonus = 0;
                    if (onBedrockFloor) {
                        var belowState = player.level().getBlockState(standBlock.below());
                        if (belowState.is(Blocks.BEDROCK)) {
                            bedrockFloorBonus = 15.0;
                        }
                    }

                    double hotspotPenalty = 0;
                    if (!cachedHotspots.isEmpty()) {
                        for (Vec3 hs : cachedHotspots) {
                            double hsDist = standVec.distanceTo(hs);
                            if (hsDist < 5.0) {
                                hotspotPenalty += (5.0 - hsDist) * 3.0;
                            }
                        }
                    }

                    double score = bestNet - distFromCurrent * 0.3 + meleeProxBonus
                        + noKBPositionBonus + bedrockFloorBonus - hotspotPenalty;
                    if (score > bestScore) {
                        bestScore = score;
                        bestPos = standVec;
                    }
                }
            }
        }

        // Skip "already good" check when target moved significantly
        if (!targetMoved && bestPos != null && currentScore > 0 && bestScore < currentScore * 1.2) {
            return null;
        }

        return bestPos;
    }

    /**
     * Score a standing position against known crystal bases with angle awareness.
     */
    private double scorePosition(BlockPos standBlock, LocalPlayer player, LivingEntity target, List<BlockPos> crystalBases) {
        Vec3 standVec = new Vec3(standBlock.getX() + 0.5, standBlock.getY(), standBlock.getZ() + 0.5);
        Vec3 targetVec = target.position();
        double bestNet = Double.NEGATIVE_INFINITY;
        for (BlockPos base : crystalBases) {
            Vec3 explPos = new Vec3(base.getX() + 0.5, base.getY() + 1.0, base.getZ() + 0.5);
            double distToExpl = standVec.distanceTo(explPos);
            if (distToExpl > placeRange + 1) continue;

            double tDmg = calculateDamage(explPos, target);
            boolean shielded = standBlock.getY() <= base.getY();
            int heightDiff2 = standBlock.getY() - base.getY();
            double selfDmg = estimateSelfDamage(distToExpl, shielded);

            double abovePenalty = heightDiff2 <= 0 ? 0.0 : (heightDiff2 == 1 ? 12.0 : 20.0);
            double sameYBonus = (standBlock.getY() == base.getY()) ? 8.0 : 0.0;
            double belowBonus = (standBlock.getY() < base.getY()) ? 4.0 : 0.0;

            Vec3 baseCenter = new Vec3(base.getX() + 0.5, base.getY() + 0.5, base.getZ() + 0.5);
            double bpX = standVec.x - baseCenter.x;
            double bpZ = standVec.z - baseCenter.z;
            double btX = targetVec.x - baseCenter.x;
            double btZ = targetVec.z - baseCenter.z;
            double bpLen = Math.sqrt(bpX * bpX + bpZ * bpZ);
            double btLen = Math.sqrt(btX * btX + btZ * btZ);
            double angleBonus = 0;
            if (bpLen > 0.1 && btLen > 0.1) {
                double dot = (bpX * btX + bpZ * btZ) / (bpLen * btLen);
                angleBonus = (1.0 - dot) * 4.0;
            }

            double net = tDmg - selfDmg * 2.0 - abovePenalty + sameYBonus + belowBonus + angleBonus;
            if (net > bestNet) bestNet = net;
        }
        return bestNet;
    }

    private boolean canStandAt(BlockPos pos, LocalPlayer player) {
        var level = player.level();
        if (level.getBlockState(pos.below()).getCollisionShape(level, pos.below()).isEmpty()) return false;
        if (!level.getBlockState(pos).getCollisionShape(level, pos).isEmpty()) return false;
        if (!level.getBlockState(pos.above()).getCollisionShape(level, pos.above()).isEmpty()) return false;
        return true;
    }

    private void pruneRecentTeleports() {
        int expiryWindow = underSustainedAttack ? 20 : 40;
        int expiry = tickCount - expiryWindow;
        for (int i = recentTeleportPositions.size() - 1; i >= 0; i--) {
            if (recentTeleportTicks.get(i) < expiry) {
                recentTeleportPositions.remove(i);
                recentTeleportTicks.remove(i);
            }
        }
        while (recentTeleportPositions.size() > 6) {
            recentTeleportPositions.remove(0);
            recentTeleportTicks.remove(0);
        }
    }

    private boolean isOscillatingPosition(Vec3 pos) {
        for (Vec3 recent : recentTeleportPositions) {
            if (pos.distanceToSqr(recent) < 9.0) return true;
        }
        return false;
    }

    private void recordTeleport(Vec3 origin, Vec3 destination) {
        pruneRecentTeleports();
        recentTeleportPositions.add(origin);
        recentTeleportTicks.add(tickCount);
        recentTeleportPositions.add(destination);
        recentTeleportTicks.add(tickCount);
    }

    private void clearRecentTeleports() {
        recentTeleportPositions.clear();
        recentTeleportTicks.clear();
    }

    // ====== Threat Hotspot Tracking ======

    private void recordThreat(Vec3 pos) {
        recentThreatPositions.add(pos);
        recentThreatTicks.add(tickCount);
    }

    private void pruneRecentThreats() {
        int expiry = tickCount - 60;
        for (int i = recentThreatPositions.size() - 1; i >= 0; i--) {
            if (recentThreatTicks.get(i) < expiry) {
                recentThreatPositions.remove(i);
                recentThreatTicks.remove(i);
            }
        }
    }

    /**
     * Cluster recent threat positions into hotspots.
     * A hotspot = centroid of a group of 3+ threats within 3 blocks of each other.
     */
    private List<Vec3> computeHotspots() {
        int n = recentThreatPositions.size();
        if (n < 3) return List.of();

        boolean[] used = new boolean[n];
        List<Vec3> hotspots = new ArrayList<>();

        for (int i = 0; i < n; i++) {
            if (used[i]) continue;
            Vec3 center = recentThreatPositions.get(i);
            double sumX = center.x, sumY = center.y, sumZ = center.z;
            int count = 1;
            used[i] = true;

            for (int j = i + 1; j < n; j++) {
                if (used[j]) continue;
                if (center.distanceToSqr(recentThreatPositions.get(j)) < 9.0) {
                    Vec3 p = recentThreatPositions.get(j);
                    sumX += p.x;
                    sumY += p.y;
                    sumZ += p.z;
                    count++;
                    used[j] = true;
                }
            }

            if (count >= 3) {
                hotspots.add(new Vec3(sumX / count, sumY / count, sumZ / count));
            }
        }
        return hotspots;
    }

    private double estimateHotspotDamage(Vec3 standPos, List<Vec3> hotspots) {
        double worst = 0;
        int standY = BlockPos.containing(standPos).getY();
        for (Vec3 hs : hotspots) {
            double dist = standPos.distanceTo(hs);
            boolean shielded = standY <= BlockPos.containing(hs).getY();
            double dmg = estimateSelfDamage(dist, shielded);
            if (dmg > worst) worst = dmg;
        }
        return worst;
    }

    private void clearThreatTracking() {
        recentThreatPositions.clear();
        recentThreatTicks.clear();
        cachedHotspots = List.of();
        underSustainedAttack = false;
    }

    // ====== Anchor Threat Tracking ======

    private void recordAnchorThreat(Vec3 pos) {
        recentAnchorThreats.add(pos);
        recentAnchorTicks.add(tickCount);
    }

    private void pruneRecentAnchorThreats() {
        int expiry = tickCount - 60;
        for (int i = recentAnchorThreats.size() - 1; i >= 0; i--) {
            if (recentAnchorTicks.get(i) < expiry) {
                recentAnchorThreats.remove(i);
                recentAnchorTicks.remove(i);
            }
        }
    }

    private double computeAnchorProximityPenalty(LocalPlayer player, Vec3 standVec) {
        double penalty = 0;
        for (Vec3 anchorPos : recentAnchorThreats) {
            double dist = standVec.distanceTo(anchorPos);
            if (dist < 6.0) {
                penalty += (6.0 - dist) * 5.0;
            }
        }
        BlockPos standBlock = BlockPos.containing(standVec);
        var level = player.level();
        var dimension = level.dimension();
        if (dimension == net.minecraft.world.level.Level.NETHER) return penalty;
        for (int dx = -5; dx <= 5; dx++) {
            for (int dz = -5; dz <= 5; dz++) {
                if (dx * dx + dz * dz > 25) continue;
                for (int dy = -3; dy <= 3; dy++) {
                    BlockPos bp = standBlock.offset(dx, dy, dz);
                    var state = level.getBlockState(bp);
                    if (state.is(Blocks.RESPAWN_ANCHOR)) {
                        int charge = state.getValue(RespawnAnchorBlock.CHARGE);
                        if (charge > 0) {
                            double dist = standVec.distanceTo(Vec3.atCenterOf(bp));
                            if (dist < 6.0) {
                                penalty += (6.0 - dist) * 8.0;
                            }
                        }
                    }
                }
            }
        }
        return penalty;
    }

    private boolean isOscillatingPositionWide(Vec3 pos) {
        for (Vec3 recent : recentTeleportPositions) {
            if (pos.distanceToSqr(recent) < 36.0) return true;
        }
        return false;
    }

    // ====== Bedrock Floor Detection ======

    private boolean detectBedrockFloor(LocalPlayer player) {
        BlockPos feet = player.blockPosition();
        int bedrockCount = 0;
        for (int dx = -2; dx <= 2; dx++) {
            for (int dz = -2; dz <= 2; dz++) {
                BlockPos below = feet.offset(dx, -1, dz);
                if (player.level().getBlockState(below).is(Blocks.BEDROCK)) {
                    bedrockCount++;
                }
            }
        }
        return bedrockCount >= 15;
    }

    // ====== Bedrock Floor Strategy ======

    private void tryBedrockFloorStrategy(Minecraft mc, LocalPlayer player, LivingEntity target) {
        if (obsidianTickCounter > 0) return;
        int obsSlot = findObsidianSlot(player);
        Vec3 playerPos = player.position();
        Vec3 targetVec = target.position();
        Vec3 toTarget = targetVec.subtract(playerPos);
        double distToTarget = Math.sqrt(toTarget.x * toTarget.x + toTarget.z * toTarget.z);
        if (distToTarget < 0.5 || distToTarget > placeRange + 2) return;
        Vec3 dirToTarget = toTarget.normalize();

        var level = player.level();
        BlockPos playerBlock = player.blockPosition();

        if (obsSlot != -1) {
            BlockPos bestShield = null;
            double bestShieldScore = Double.NEGATIVE_INFINITY;
            for (int d = 1; d <= 3; d++) {
                BlockPos candidate = BlockPos.containing(
                    playerPos.x + dirToTarget.x * d,
                    playerBlock.getY(),
                    playerPos.z + dirToTarget.z * d);
                if (!canPlaceObsidianAt(candidate, player)) continue;
                Direction face = findPlaceFace(candidate, player);
                if (face == null) continue;
                double distFromTarget = Vec3.atCenterOf(candidate).distanceTo(targetVec);
                double score = -distFromTarget + d * 0.5;
                if (score > bestShieldScore) {
                    bestShieldScore = score;
                    bestShield = candidate;
                }
            }
            if (bestShield != null) {
                placeBlockAt(mc, player, bestShield, obsSlot);
                obsidianTickCounter = 2;
                return;
            }
        }

        if (placeTickCounter > 0) return;
        BlockPos bestCrystalBase = null;
        double bestCrystalScore = Double.NEGATIVE_INFINITY;
        int range = (int) Math.ceil(placeRange);
        for (int dx = -range; dx <= range; dx++) {
            for (int dz = -range; dz <= range; dz++) {
                if (dx * dx + dz * dz > range * range) continue;
                for (int dy = -2; dy <= 0; dy++) {
                    BlockPos base = playerBlock.offset(dx, dy, dz);
                    if (!canPlaceCrystal(base, player)) continue;
                    Vec3 explPos = new Vec3(base.getX() + 0.5, base.getY() + 1.0, base.getZ() + 0.5);
                    double tDmg = calculateDamage(explPos, target);
                    if (tDmg < minDamage) continue;
                    double selfDist = playerPos.distanceTo(explPos);
                    boolean shielded = playerBlock.getY() <= base.getY();
                    double selfDmg = estimateSelfDamage(selfDist, shielded);
                    if (antiSuicide && selfDmg >= player.getHealth() + player.getAbsorptionAmount()) continue;
                    if (selfDmg > maxSelfDamage) continue;
                    Vec3 toBase = Vec3.atCenterOf(base).subtract(playerPos).normalize();
                    double forwardDot = dirToTarget.x * toBase.x + dirToTarget.z * toBase.z;
                    double score = tDmg - selfDmg * 0.5 + (forwardDot > 0 ? forwardDot * 6.0 : 0);
                    if (score > bestCrystalScore) {
                        bestCrystalScore = score;
                        bestCrystalBase = base;
                    }
                }
            }
        }
        if (bestCrystalBase != null) {
            placeCrystalAt(mc, player, bestCrystalBase);
        }
    }

    // ====== No-KB Pincer Position ======

    private Vec3 findNoKBPincerPosition(LocalPlayer player, LivingEntity target) {
        Vec3 playerPos = player.position();
        Vec3 targetVec = target.position();
        BlockPos targetBlock = target.blockPosition();
        int targetY = targetBlock.getY();
        var level = player.level();

        Vec3 bestPos = null;
        double bestScore = Double.NEGATIVE_INFINITY;

        for (int x = -6; x <= 6; x++) {
            for (int z = -6; z <= 6; z++) {
                if (x * x + z * z > 36) continue;
                for (int y = -2; y <= 2; y++) {
                    BlockPos standBlock = targetBlock.offset(x, y, z);
                    if (!canStandAt(standBlock, player)) continue;

                    Vec3 standVec = new Vec3(standBlock.getX() + 0.5, standBlock.getY(), standBlock.getZ() + 0.5);
                    double distToTarget = standVec.distanceTo(targetVec);
                    if (distToTarget < 2.0 || distToTarget > placeRange + 1) continue;

                    double distFromCurrent = playerPos.distanceTo(standVec);
                    double maxMove = pearlPosition ? 30.0 : 6.0;
                    if (distFromCurrent > maxMove) continue;

                    boolean hasBaseNearTarget = false;
                    double bestDmg = 0;
                    for (int bx = -2; bx <= 2; bx++) {
                        for (int bz = -2; bz <= 2; bz++) {
                            for (int by = -1; by <= 0; by++) {
                                BlockPos base = targetBlock.offset(bx, by, bz);
                                var state = level.getBlockState(base);
                                if (!state.is(Blocks.OBSIDIAN) && !state.is(Blocks.BEDROCK)) continue;
                                BlockPos a1 = base.above();
                                if (!level.getBlockState(a1).getCollisionShape(level, a1).isEmpty()) continue;
                                Vec3 explPos = new Vec3(base.getX() + 0.5, base.getY() + 1.0, base.getZ() + 0.5);
                                if (standVec.distanceTo(explPos) > placeRange) continue;
                                double dmg = calculateDamage(explPos, target);
                                if (dmg > bestDmg) bestDmg = dmg;
                                hasBaseNearTarget = true;
                            }
                        }
                    }
                    if (!hasBaseNearTarget) continue;

                    double sameYBonus = (standBlock.getY() == targetY) ? 10.0 : 0;
                    double shieldBonus = hasSolidBlockBetween(level, standVec, targetVec, standBlock.getY()) ? 8.0 : 0;

                    Vec3 dirPlayerToTarget = targetVec.subtract(playerPos).normalize();
                    Vec3 dirStandToTarget = targetVec.subtract(standVec).normalize();
                    double oppositeDot = -(dirPlayerToTarget.x * dirStandToTarget.x
                        + dirPlayerToTarget.z * dirStandToTarget.z);
                    double pincerBonus = Math.max(0, oppositeDot) * 6.0;

                    double score = bestDmg + sameYBonus + shieldBonus + pincerBonus - distFromCurrent * 0.3;
                    if (score > bestScore) {
                        bestScore = score;
                        bestPos = standVec;
                    }
                }
            }
        }
        return bestPos;
    }

    private boolean hasSolidBlockBetween(net.minecraft.world.level.Level level, Vec3 from, Vec3 to, int y) {
        double dx = to.x - from.x;
        double dz = to.z - from.z;
        double dist = Math.sqrt(dx * dx + dz * dz);
        if (dist < 1.5) return false;
        int steps = (int) Math.ceil(dist);
        for (int s = 1; s < steps; s++) {
            double t = (double) s / steps;
            int bx = (int) Math.floor(from.x + dx * t);
            int bz = (int) Math.floor(from.z + dz * t);
            BlockPos bp = new BlockPos(bx, y, bz);
            var state = level.getBlockState(bp);
            if (state.is(Blocks.OBSIDIAN) || state.is(Blocks.BEDROCK)) return true;
        }
        return false;
    }

    private boolean isBlockEntityFree(BlockPos pos, net.minecraft.world.level.Level level) {
        // Horizontal margin (0.25) handles client/server entity position discrepancy.
        // NO vertical margin: entities standing on top of a block (feet at Y+1) must not
        // falsely block placement at Y — vanilla uses strict inequality at boundaries.
        AABB blockBox = new AABB(
            pos.getX() - 0.25, pos.getY(), pos.getZ() - 0.25,
            pos.getX() + 1.25, pos.getY() + 1.0, pos.getZ() + 1.25);
        List<Entity> entities = cachedCollidableEntities;
        if (entities != null) {
            for (Entity e : entities) {
                if (e.getBoundingBox().intersects(blockBox)) return false;
            }
            return true;
        }
        return level.getEntities((Entity) null, blockBox,
            e -> e.isAlive() && (e instanceof LivingEntity || e instanceof EndCrystal)).isEmpty();
    }

    /**
     * Minimum gap distance from a block position to any nearby entity's bounding box.
     * Returns 0 if overlapping, positive value if separated. Higher = safer to place.
     * Excludes the local player and the attack target — we WANT to place near the target,
     * this metric only penalizes proximity to OTHER entities that might block placement.
     */
    private double blockEntityClearance(BlockPos pos, LocalPlayer player, Entity excludeTarget) {
        List<Entity> entities = cachedCollidableEntities;
        if (entities == null || entities.isEmpty()) return 10.0;

        double bx1 = pos.getX(), by1 = pos.getY(), bz1 = pos.getZ();
        double bx2 = bx1 + 1.0, by2 = by1 + 1.0, bz2 = bz1 + 1.0;

        double minClearance = 10.0;
        for (Entity e : entities) {
            if (e == player || e == excludeTarget) continue;
            AABB bb = e.getBoundingBox();
            double dx = Math.max(0, Math.max(bx1 - bb.maxX, bb.minX - bx2));
            double dy = Math.max(0, Math.max(by1 - bb.maxY, bb.minY - by2));
            double dz = Math.max(0, Math.max(bz1 - bb.maxZ, bb.minZ - bz2));
            double dist = Math.sqrt(dx * dx + dy * dy + dz * dz);
            if (dist < minClearance) minClearance = dist;
        }
        return minClearance;
    }

    /**
     * Check if the target is effectively enclosed by blast-resistant blocks.
     * Two checks:
     * 1) Geometric: blast-resistant walls on all 4 horizontal sides → enclosed
     * 2) Damage-based: no base REACHABLE by the player deals significant damage
     */
    private boolean isTargetEnclosed(LivingEntity target, LocalPlayer player) {
        BlockPos tp = target.blockPosition();
        var level = target.level();
        Vec3 targetVec = target.position();

        // Quick geometric check: blast-resistant blocks on all 4 cardinal sides
        int wallCount = 0;
        for (Direction dir : Direction.Plane.HORIZONTAL) {
            BlockPos adj = tp.relative(dir);
            boolean footWall = level.getBlockState(adj).is(Blocks.OBSIDIAN)
                || level.getBlockState(adj).is(Blocks.BEDROCK);
            boolean headWall = level.getBlockState(adj.above()).is(Blocks.OBSIDIAN)
                || level.getBlockState(adj.above()).is(Blocks.BEDROCK);
            if (footWall || headWall) wallCount++;
        }
        if (wallCount >= 4) return true;

        // Damage-based check with player reachability
        List<BlockPos> bases = new ArrayList<>();
        for (int x = -2; x <= 2; x++) {
            for (int z = -2; z <= 2; z++) {
                for (int y = -1; y <= 0; y++) {
                    BlockPos base = tp.offset(x, y, z);
                    var state = level.getBlockState(base);
                    if (!state.is(Blocks.OBSIDIAN) && !state.is(Blocks.BEDROCK)) continue;
                    BlockPos aboveBase = base.above();
                    if (!level.getBlockState(aboveBase).getCollisionShape(level, aboveBase).isEmpty()) continue;
                    bases.add(base);
                }
            }
        }
        if (bases.isEmpty()) return false;

        bases.sort(Comparator.comparingDouble(b ->
            b.distToCenterSqr(targetVec.x, targetVec.y, targetVec.z)));
        int limit = Math.min(bases.size(), 6);

        Vec3 playerVec = player.position();
        double reachSq = (placeRange + 1) * (placeRange + 1);

        for (int i = 0; i < limit; i++) {
            BlockPos base = bases.get(i);
            Vec3 explPos = new Vec3(base.getX() + 0.5, base.getY() + 1.0, base.getZ() + 0.5);
            if (playerVec.distanceToSqr(explPos) > reachSq) continue;
            double dmg = calculateDamage(explPos, target);
            if (dmg >= 1.5) return false;
        }
        return true;
    }

    /**
     * When the target is enclosed and we can only melee, find a position
     * within melee range of the target.
     */
    private Vec3 findMeleePosition(LocalPlayer player, LivingEntity target) {
        BlockPos targetPos = target.blockPosition();
        Vec3 targetVec = target.position();
        Vec3 bestPos = null;
        double bestScore = Double.NEGATIVE_INFINITY;

        for (int x = -3; x <= 3; x++) {
            for (int z = -3; z <= 3; z++) {
                if (x * x + z * z > 10) continue;
                for (int y = -4; y <= 4; y++) {
                    BlockPos standBlock = targetPos.offset(x, y, z);
                    if (!canStandAt(standBlock, player)) continue;

                    Vec3 standVec = new Vec3(standBlock.getX() + 0.5, standBlock.getY(), standBlock.getZ() + 0.5);
                    double distToTarget = standVec.distanceTo(targetVec);
                    if (distToTarget > MELEE_RANGE || distToTarget < 0.5) continue;

                    double distFromCurrent = player.position().distanceTo(standVec);
                    double maxMoveDist = pearlPosition ? 30.0 : 6.0;
                    if (distFromCurrent > maxMoveDist) continue;

                    double score = -distToTarget - distFromCurrent * 0.3;
                    if (score > bestScore) {
                        bestScore = score;
                        bestPos = standVec;
                    }
                }
            }
        }
        return bestPos;
    }

    /**
     * Estimate self-damage for a hypothetical player position.
     * When player Y == obsidian Y, the obsidian blocks ~70% of explosion rays.
     */
    private double estimateSelfDamage(double distance, boolean behindObsidian) {
        double radius = 12.0;
        if (distance >= radius) return 0;
        double impact = (1.0 - distance / radius);
        double rawDamage = (impact * impact + impact) / 2.0 * 7.0 * radius + 1;
        if (behindObsidian) rawDamage *= 0.3;
        return rawDamage;
    }

    private boolean isEffectiveNoKB() {
        return noKBMode || autoDetectedNoKB;
    }

    private void tickNoKBDetection() {
        if (!pendingKBCheck) return;
        if (lastMeleeTarget == null || !lastMeleeTarget.isAlive()) {
            pendingKBCheck = false;
            return;
        }
        // Wait 3 ticks for the server knockback response to arrive
        if (tickCount - pendingKBCheckTick < 3) return;
        pendingKBCheck = false;

        double yDelta = Math.abs(lastMeleeTarget.getY() - preHitTargetY);
        meleeHitCount++;
        if (yDelta < 0.15) {
            noKBHitCount++;
        }
        if (meleeHitCount >= 3) {
            autoDetectedNoKB = noKBHitCount >= 2;
            meleeHitCount = 0;
            noKBHitCount = 0;
        }
    }

    private boolean tryMeleeAttack(Minecraft mc, LocalPlayer player, LivingEntity target, boolean targetEnclosed) {
        boolean effectiveNoKB = isEffectiveNoKB();
        if (!effectiveNoKB && !targetEnclosed && !target.onGround()) return false;
        if (player.distanceTo(target) > MELEE_RANGE) return false;

        int swordSlot = findSwordSlot(player, effectiveNoKB);
        if (swordSlot == -1) return false;

        if (player.getAttackStrengthScale(0.5f) < 0.8f) return false;

        int prevSlot = player.getInventory().getSelectedSlot();
        if (swordSlot != prevSlot) {
            selectHotbarSlot(player, swordSlot);
        }

        if (player.getAttackStrengthScale(0.5f) < 0.9f) {
            return false;
        }

        // Reset detection state when switching targets
        if (target != lastMeleeTarget && lastMeleeTarget != null) {
            meleeHitCount = 0;
            noKBHitCount = 0;
            autoDetectedNoKB = false;
            pendingKBCheck = false;
        }

        // Record pre-hit Y for cross-tick knockback detection
        preHitTargetY = target.getY();
        pendingKBCheck = true;
        pendingKBCheckTick = tickCount;
        lastMeleeTarget = target;

        mc.gameMode.attack(player, target);
        player.swing(InteractionHand.MAIN_HAND);

        return true;
    }

    private int findSwordSlot(LocalPlayer player, boolean preferDamage) {
        int bestSlot = -1;
        float bestScore = 0;

        var enchantReg = player.level().registryAccess().lookupOrThrow(Registries.ENCHANTMENT);
        var knockbackHolder = enchantReg.getOrThrow(Enchantments.KNOCKBACK);

        for (int i = 0; i < 9; i++) {
            ItemStack stack = player.getInventory().getItem(i);
            if (SWORDS.contains(stack.getItem())) {
                float dmg = getItemAttackDamage(stack.getItem());
                int kb = EnchantmentHelper.getItemEnchantmentLevel(knockbackHolder, stack);
                float score;
                if (preferDamage) {
                    score = dmg * 3.0f + kb * 1.0f;
                } else {
                    float kbBonus = kb > 0 ? (kb == 1 ? 12 : 10) : 0;
                    score = dmg + kbBonus;
                }
                if (score > bestScore) {
                    bestScore = score;
                    bestSlot = i;
                }
            }
        }
        return bestSlot;
    }

    private static float getItemAttackDamage(Item item) {
        if (item == Items.NETHERITE_SWORD) return 8;
        if (item == Items.DIAMOND_SWORD) return 7;
        if (item == Items.IRON_SWORD) return 6;
        if (item == Items.STONE_SWORD) return 5;
        if (item == Items.GOLDEN_SWORD) return 4;
        if (item == Items.WOODEN_SWORD) return 4;
        return 1;
    }

    // ====== Respawn Anchor State Machine ======

    private void tickAnchor(Minecraft mc, LocalPlayer player, LivingEntity target) {
        if (anchorTickCounter > 0) {
            anchorTickCounter--;
            return;
        }

        switch (anchorState) {
            case 0: // IDLE - find placement
                if (findAnchorSlot(player) == -1 || findGlowstoneSlot(player) == -1) return;
                anchorTargetPos = findAnchorPlacement(player, target);
                if (anchorTargetPos == null) return;
                anchorShieldPos = findShieldPosition(player, anchorTargetPos);
                if (anchorShieldPos != null && findObsidianSlot(player) != -1) {
                    anchorState = 1;
                } else {
                    anchorState = 2;
                }
                break;

            case 1: // PLACE OBSIDIAN SHIELD between player and anchor
                if (anchorShieldPos == null || findObsidianSlot(player) == -1) {
                    anchorState = 2;
                    break;
                }
                if (placeBlockAt(mc, player, anchorShieldPos, findObsidianSlot(player))) {
                    anchorState = 2;
                    anchorTickCounter = anchorStepDelay();
                } else {
                    anchorState = 2;
                }
                break;

            case 2: // PLACE RESPAWN ANCHOR
                int anchorSlot = findAnchorSlot(player);
                if (anchorSlot == -1) { resetAnchorState(); return; }
                if (!player.level().getBlockState(anchorTargetPos).getCollisionShape(player.level(), anchorTargetPos).isEmpty()
                    || !isBlockEntityFree(anchorTargetPos, player.level())) {
                    resetAnchorState(); return;
                }
                if (placeBlockAt(mc, player, anchorTargetPos, anchorSlot)) {
                    anchorState = 3;
                    anchorTickCounter = anchorStepDelay();
                } else {
                    resetAnchorState();
                }
                break;

            case 3: // CHARGE with glowstone
                int gsSlot = findGlowstoneSlot(player);
                if (gsSlot == -1) { resetAnchorState(); return; }
                if (!player.level().getBlockState(anchorTargetPos).is(Blocks.RESPAWN_ANCHOR)) {
                    resetAnchorState(); return;
                }
                selectHotbarSlot(player, gsSlot);
                Vec3 hitVec3 = Vec3.atCenterOf(anchorTargetPos);
                BlockHitResult hit3 = new BlockHitResult(hitVec3, Direction.UP, anchorTargetPos, false);
                mc.gameMode.useItemOn(player, InteractionHand.MAIN_HAND, hit3);
                player.swing(InteractionHand.MAIN_HAND);
                anchorState = 4;
                anchorTickCounter = anchorStepDelay();
                break;

            case 4: // DETONATE - right-click with non-glowstone item
                if (!player.level().getBlockState(anchorTargetPos).is(Blocks.RESPAWN_ANCHOR)) {
                    resetAnchorState(); return;
                }
                int detonateSlot = findSwordSlot(player, false);
                if (detonateSlot == -1) detonateSlot = 0;
                selectHotbarSlot(player, detonateSlot);
                Vec3 hitVec4 = Vec3.atCenterOf(anchorTargetPos);
                BlockHitResult hit4 = new BlockHitResult(hitVec4, Direction.UP, anchorTargetPos, false);
                mc.gameMode.useItemOn(player, InteractionHand.MAIN_HAND, hit4);
                player.swing(InteractionHand.MAIN_HAND);
                resetAnchorState();
                anchorTickCounter = aggressive ? 2 : 10;
                break;

            default:
                resetAnchorState();
                break;
        }
    }

    private int anchorStepDelay() {
        return aggressive ? 0 : ANCHOR_STEP_DELAY;
    }

    private void resetAnchorState() {
        anchorState = 0;
        anchorTargetPos = null;
        anchorShieldPos = null;
    }

    /**
     * Find the best position to place a respawn anchor near the target.
     * Prefers positions between the player and target for optimal attack angle.
     */
    private BlockPos findAnchorPlacement(LocalPlayer player, LivingEntity target) {
        BlockPos targetPos = target.blockPosition();
        int range = (int) Math.ceil(placeRange);
        var level = player.level();
        Vec3 playerPos = player.position();
        Vec3 targetVec = target.position();
        double placeRangeSq = placeRange * placeRange;

        BlockPos bestPos = null;
        double bestScore = Double.NEGATIVE_INFINITY;

        for (int x = -range; x <= range; x++) {
            for (int z = -range; z <= range; z++) {
                if (x * x + z * z > (range + 1) * (range + 1)) continue;
                for (int y = -5; y <= 5; y++) {
                    BlockPos pos = targetPos.offset(x, y, z);

                    if (!level.getBlockState(pos).getCollisionShape(level, pos).isEmpty()) continue;
                    if (!isBlockEntityFree(pos, level)) continue;
                    if (level.getBlockState(pos.below()).getCollisionShape(level, pos.below()).isEmpty()) continue;
                    if (findPlaceFace(pos, player) == null) continue;

                    Vec3 posCenter = Vec3.atCenterOf(pos);
                    if (playerPos.distanceToSqr(posCenter) > placeRangeSq) continue;

                    double targetDamage = calculateAnchorDamage(posCenter, target);
                    double selfDist = playerPos.distanceTo(posCenter);
                    double selfDamage = estimateAnchorSelfDamage(selfDist, true);

                    if (antiSuicide && selfDamage >= player.getHealth() + player.getAbsorptionAmount()) continue;
                    if (selfDamage > maxSelfDamage) continue;
                    if (targetDamage < minDamage) continue;

                    double distToTarget = targetVec.distanceTo(posCenter);
                    double belowBonus = (pos.getY() < targetPos.getY()) ? 5.0 : 0.0;
                    double directlyBelowBonus = (pos.getY() == targetPos.getY() - 1
                        && Math.abs(pos.getX() + 0.5 - target.getX()) < 1.0
                        && Math.abs(pos.getZ() + 0.5 - target.getZ()) < 1.0) ? 8.0 : 0.0;

                    // Angle bonus: prefer placing anchor between player and target
                    double bpX = playerPos.x - posCenter.x;
                    double bpZ = playerPos.z - posCenter.z;
                    double btX = targetVec.x - posCenter.x;
                    double btZ = targetVec.z - posCenter.z;
                    double bpLen = Math.sqrt(bpX * bpX + bpZ * bpZ);
                    double btLen = Math.sqrt(btX * btX + btZ * btZ);
                    double angleBonus = 0;
                    if (bpLen > 0.1 && btLen > 0.1) {
                        double dot = (bpX * btX + bpZ * btZ) / (bpLen * btLen);
                        angleBonus = (1.0 - dot) * 3.0;
                    }

                    double clearance = blockEntityClearance(pos, player, target);
                    if (clearance < 0.3) continue;
                    double clearanceBonus = Math.min(clearance, 2.0) * 2.5;

                    double score = targetDamage - selfDamage * 0.5 + belowBonus + directlyBelowBonus
                        + angleBonus + clearanceBonus - distToTarget * 0.3;
                    if (score > bestScore) {
                        bestScore = score;
                        bestPos = pos;
                    }
                }
            }
        }
        return bestPos;
    }

    private BlockPos findShieldPosition(LocalPlayer player, BlockPos anchorPos) {
        Vec3 playerPos = player.position();
        Vec3 anchorCenter = Vec3.atCenterOf(anchorPos);
        Vec3 dir = playerPos.subtract(anchorCenter).normalize();

        int dx = (int) Math.round(dir.x);
        int dz = (int) Math.round(dir.z);
        if (dx == 0 && dz == 0) dx = 1;

        BlockPos candidate = anchorPos.offset(dx, 0, dz);
        if (isValidShieldPos(candidate, player)) return candidate;

        for (Direction hDir : Direction.Plane.HORIZONTAL) {
            candidate = anchorPos.relative(hDir);
            Vec3 cCenter = Vec3.atCenterOf(candidate);
            if (cCenter.distanceTo(playerPos) < anchorCenter.distanceTo(playerPos)) {
                if (isValidShieldPos(candidate, player)) return candidate;
            }
        }
        return null;
    }

    private boolean isValidShieldPos(BlockPos pos, LocalPlayer player) {
        var level = player.level();
        if (!level.getBlockState(pos).getCollisionShape(level, pos).isEmpty()) return false;
        if (!isBlockEntityFree(pos, level)) return false;
        return findPlaceFace(pos, player) != null;
    }

    private boolean placeBlockAt(Minecraft mc, LocalPlayer player, BlockPos pos, int itemSlot) {
        if (itemSlot == -1) {
            debugPlacementLog("ROLLBACK_ACTION", "CrystalPvpManager.placeBlockAt", "place block failed missing slot",
                "\"block\":" + blockJson(pos) + "," + dashCaDebugState(player));
            return false;
        }
        if (!player.level().getBlockState(pos).getCollisionShape(player.level(), pos).isEmpty()) {
            debugPlacementLog("ROLLBACK_ACTION", "CrystalPvpManager.placeBlockAt", "place block failed occupied block",
                "\"block\":" + blockJson(pos)
                    + ",\"state\":\"" + jsonEscape(String.valueOf(player.level().getBlockState(pos))) + "\""
                    + "," + dashCaDebugState(player));
            return false;
        }
        if (!isBlockEntityFree(pos, player.level())) {
            debugPlacementLog("ROLLBACK_ACTION", "CrystalPvpManager.placeBlockAt", "place block failed entity collision",
                "\"block\":" + blockJson(pos) + "," + dashCaDebugState(player));
            return false;
        }
        selectHotbarSlot(player, itemSlot);

        BlockHitResult hit = blockPlaceHitResult(pos, player);
        if (hit == null || !canReachHit(player, hit)) {
            debugPlacementLog("ROLLBACK_ACTION", "CrystalPvpManager.placeBlockAt", "place block failed hit or reach",
                "\"block\":" + blockJson(pos) + ",\"hit\":" + hitJson(hit)
                    + ",\"eye\":" + vecJson(player.getEyePosition(1.0f))
                    + ",\"reach\":" + (hit == null ? -1.0 : player.getEyePosition(1.0f).distanceTo(hit.getLocation()))
                    + "," + dashCaDebugState(player));
            return false;
        }
        debugPlacementLog("ROLLBACK_ACTION", "CrystalPvpManager.placeBlockAt", "sending useItemOn for block place",
            "\"block\":" + blockJson(pos) + ",\"itemSlot\":" + itemSlot
                + ",\"hit\":" + hitJson(hit)
                + ",\"reach\":" + player.getEyePosition(1.0f).distanceTo(hit.getLocation())
                + "," + dashCaDebugState(player));
        mc.gameMode.useItemOn(player, InteractionHand.MAIN_HAND, hit);
        player.swing(InteractionHand.MAIN_HAND);
        return true;
    }

    private BlockHitResult blockPlaceHitResult(BlockPos pos, LocalPlayer player) {
        Direction face = findPlaceFace(pos, player);
        if (face == null) return null;
        BlockPos neighborPos = pos.relative(face);
        Direction clickFace = face.getOpposite();
        Vec3 hitVec = Vec3.atCenterOf(neighborPos).add(
            clickFace.getStepX() * 0.5, clickFace.getStepY() * 0.5, clickFace.getStepZ() * 0.5);
        return new BlockHitResult(hitVec, clickFace, neighborPos, false);
    }

    private int findAnchorSlot(LocalPlayer player) {
        for (int i = 0; i < 9; i++) {
            if (player.getInventory().getItem(i).is(Items.RESPAWN_ANCHOR)) {
                return i;
            }
        }
        return -1;
    }

    private int findGlowstoneSlot(LocalPlayer player) {
        for (int i = 0; i < 9; i++) {
            if (player.getInventory().getItem(i).is(Items.GLOWSTONE)) {
                return i;
            }
        }
        return -1;
    }

    public static double calculateAnchorDamage(Vec3 explosionPos, LivingEntity target) {
        double distance = target.position().distanceTo(explosionPos);
        double radius = 10.0;
        if (distance >= radius) return 0;

        float exposure = ServerExplosion.getSeenPercent(explosionPos, target);
        if (exposure <= 0) return 0;

        double impact = (1.0 - distance / radius) * exposure;
        double rawDamage = (impact * impact + impact) / 2.0 * 7.0 * radius + 1;

        float armor = target.getArmorValue();
        float toughness = 0;
        var toughnessAttr = target.getAttribute(Attributes.ARMOR_TOUGHNESS);
        if (toughnessAttr != null) {
            toughness = (float) toughnessAttr.getValue();
        }
        rawDamage = getDamageAfterArmor((float) rawDamage, armor, toughness);
        return Math.max(0, rawDamage);
    }

    private double estimateAnchorSelfDamage(double distance, boolean hasShield) {
        double radius = 10.0;
        if (distance >= radius) return 0;
        double impact = (1.0 - distance / radius);
        double rawDamage = (impact * impact + impact) / 2.0 * 7.0 * radius + 1;
        if (hasShield) rawDamage *= 0.2;
        return rawDamage;
    }

    // ====== Auto Totem ======

    private void tickAutoTotem(Minecraft mc, LocalPlayer player) {
        if (totemTickCounter > 0) {
            totemTickCounter--;
            return;
        }

        if (player.getOffhandItem().is(Items.TOTEM_OF_UNDYING)) return;
        if (player.containerMenu.containerId != 0) return;

        int containerSlot = findTotemContainerSlot(player);
        if (containerSlot == -1) return;

        mc.gameMode.handleInventoryMouseClick(0, containerSlot, 0, ClickType.PICKUP, player);
        mc.gameMode.handleInventoryMouseClick(0, 45, 0, ClickType.PICKUP, player);
        mc.gameMode.handleInventoryMouseClick(0, containerSlot, 0, ClickType.PICKUP, player);

        totemTickCounter = 5;
    }

    private int findTotemContainerSlot(LocalPlayer player) {
        for (int i = 0; i < 9; i++) {
            if (player.getInventory().getItem(i).is(Items.TOTEM_OF_UNDYING)) {
                return 36 + i;
            }
        }
        for (int i = 9; i < 36; i++) {
            if (player.getInventory().getItem(i).is(Items.TOTEM_OF_UNDYING)) {
                return i;
            }
        }
        return -1;
    }

    // ====== Auto Replenish Hotbar ======

    private void tickAutoReplenish(Minecraft mc, LocalPlayer player) {
        if (replenishTickCounter > 0) {
            replenishTickCounter--;
            return;
        }
        if (player.containerMenu.containerId != 0) return;

        boolean needCrystal = enabled && autoPlace && findCrystalSlot(player) == -1
            && player.getOffhandItem().is(Items.END_CRYSTAL) == false;
        boolean needObsidian = enabled && autoObsidian && findObsidianSlot(player) == -1;
        boolean needSword = enabled && autoAttack && !hasSwordInHotbar(player);
        boolean needPearl = enabled && autoPosition && pearlPosition && findPearlSlot(player) == -1;
        boolean needAnchor = enabled && autoAnchor && findAnchorSlot(player) == -1;
        boolean needGlowstone = enabled && autoAnchor && findGlowstoneSlot(player) == -1;
        boolean needGapple = autoGapple
            && findGappleSlot(player, true) == -1 && findGappleSlot(player, false) == -1;

        if (needSword && replenishSword(mc, player)) { replenishTickCounter = 3; return; }
        if (needCrystal && replenishItem(mc, player, Items.END_CRYSTAL)) { replenishTickCounter = 3; return; }
        if (needObsidian && replenishItem(mc, player, Items.OBSIDIAN)) { replenishTickCounter = 3; return; }
        if (needPearl && replenishItem(mc, player, Items.ENDER_PEARL)) { replenishTickCounter = 3; return; }
        if (needAnchor && replenishItem(mc, player, Items.RESPAWN_ANCHOR)) { replenishTickCounter = 3; return; }
        if (needGlowstone && replenishItem(mc, player, Items.GLOWSTONE)) { replenishTickCounter = 3; return; }
        if (needGapple && (replenishItem(mc, player, Items.ENCHANTED_GOLDEN_APPLE)
            || replenishItem(mc, player, Items.GOLDEN_APPLE))) { replenishTickCounter = 3; return; }

        replenishTickCounter = 10;
    }

    private boolean hasSwordInHotbar(LocalPlayer player) {
        for (int i = 0; i < 9; i++) {
            if (SWORDS.contains(player.getInventory().getItem(i).getItem())) return true;
        }
        return false;
    }

    private boolean replenishItem(Minecraft mc, LocalPlayer player, Item item) {
        for (int i = 9; i < 36; i++) {
            if (player.getInventory().getItem(i).is(item)) {
                mc.gameMode.handleInventoryMouseClick(0, i, 0, ClickType.QUICK_MOVE, player);
                return true;
            }
        }
        return false;
    }

    private boolean replenishSword(Minecraft mc, LocalPlayer player) {
        for (int i = 9; i < 36; i++) {
            if (SWORDS.contains(player.getInventory().getItem(i).getItem())) {
                mc.gameMode.handleInventoryMouseClick(0, i, 0, ClickType.QUICK_MOVE, player);
                return true;
            }
        }
        return false;
    }

    // ====== Auto Golden Apple ======

    private void tickAutoGapple(Minecraft mc, LocalPlayer player) {
        if (gappleTickCounter > 0) {
            gappleTickCounter--;
            return;
        }

        double health = player.getHealth() + player.getAbsorptionAmount();
        if (health > gappleHealth) return;

        if (player.isUsingItem()) return;

        // Prefer enchanted golden apple, fall back to regular
        int slot = findGappleSlot(player, true);
        if (slot == -1) slot = findGappleSlot(player, false);
        if (slot == -1) return;

        selectHotbarSlot(player, slot);
        mc.gameMode.useItem(player, InteractionHand.MAIN_HAND);
        gappleTickCounter = 40;
    }

    private int findGappleSlot(LocalPlayer player, boolean enchanted) {
        Item target = enchanted ? Items.ENCHANTED_GOLDEN_APPLE : Items.GOLDEN_APPLE;
        for (int i = 0; i < 9; i++) {
            if (player.getInventory().getItem(i).is(target)) {
                return i;
            }
        }
        return -1;
    }

    // ====== Ender Pearl Positioning ======

    private int findPearlSlot(LocalPlayer player) {
        for (int i = 0; i < 9; i++) {
            if (player.getInventory().getItem(i).is(Items.ENDER_PEARL)) {
                return i;
            }
        }
        return -1;
    }

    private void throwPearlToPosition(Minecraft mc, LocalPlayer player, Vec3 targetPos) {
        int pearlSlot = findPearlSlot(player);
        if (pearlSlot == -1) return;

        selectHotbarSlot(player, pearlSlot);

        Vec3 eyePos = player.getEyePosition(1.0f);
        double dx = targetPos.x - eyePos.x;
        double dy = targetPos.y - eyePos.y;
        double dz = targetPos.z - eyePos.z;
        double horizontalDist = Math.sqrt(dx * dx + dz * dz);

        float yaw = (float) Math.toDegrees(Math.atan2(-dx, dz));
        float pitch = calculatePearlPitch(horizontalDist, dy);

        float oldYaw = player.getYRot();
        float oldPitch = player.getXRot();

        player.setYRot(yaw);
        player.setXRot(pitch);

        mc.gameMode.useItem(player, InteractionHand.MAIN_HAND);
        player.swing(InteractionHand.MAIN_HAND);

        player.setYRot(oldYaw);
        player.setXRot(oldPitch);
    }

    private float calculatePearlPitch(double horizontalDist, double dy) {
        float bestPitch = 0;
        double bestError = Double.MAX_VALUE;

        for (int deg = -30; deg <= 30; deg++) {
            double rad = Math.toRadians(deg);
            double vx = Math.cos(rad) * 1.5;
            double vy = -Math.sin(rad) * 1.5;

            double simX = 0;
            double simY = 0;
            double curVx = vx;
            double curVy = vy;

            for (int t = 0; t < 200; t++) {
                simX += curVx;
                simY += curVy;
                curVy -= 0.03;
                curVx *= 0.99;
                curVy *= 0.99;

                if (simY < dy - 5 && t > 10) break;

                double errX = simX - horizontalDist;
                double errY = simY - dy;
                double timePenalty = t * 0.3;
                double err = errX * errX + errY * errY + timePenalty * timePenalty;

                if (err < bestError) {
                    bestError = err;
                    bestPitch = deg;
                }
            }
        }

        return bestPitch;
    }

    private void debugPlacementLog(String hypothesisId, String location, String message, String dataJson) {
        if (!PLACEMENT_DEBUG_ENABLED && !message.contains("head")) return;
        try {
            Path path = Path.of(DEBUG_LOG_PATH);
            Files.createDirectories(path.getParent());
            String payload = String.format(
                "{\"sessionId\":\"b8d07d\",\"runId\":\"placement-debug\",\"hypothesisId\":\"%s\",\"location\":\"%s\",\"message\":\"%s\",\"data\":{%s},\"timestamp\":%d}%n",
                jsonEscape(hypothesisId), jsonEscape(location), jsonEscape(message), dataJson, System.currentTimeMillis());
            Files.writeString(path, payload, StandardOpenOption.CREATE, StandardOpenOption.APPEND);
        } catch (Exception ignored) {
        }
    }

    private String jsonEscape(String value) {
        return value == null ? "" : value.replace("\\", "\\\\").replace("\"", "\\\"");
    }

    private String vecJson(Vec3 value) {
        if (value == null) return "null";
        return String.format("{\"x\":%.3f,\"y\":%.3f,\"z\":%.3f}", value.x, value.y, value.z);
    }

    private String blockJson(BlockPos value) {
        if (value == null) return "null";
        return String.format("{\"x\":%d,\"y\":%d,\"z\":%d}", value.getX(), value.getY(), value.getZ());
    }

    private String entityJson(LivingEntity entity) {
        if (entity == null) return "null";
        return String.format(
            "{\"id\":%d,\"type\":\"%s\",\"pos\":%s,\"alive\":%s,\"bb\":\"%s\"}",
            entity.getId(),
            jsonEscape(String.valueOf(entity.getType())),
            vecJson(entity.position()),
            entity.isAlive(),
            jsonEscape(String.valueOf(entity.getBoundingBox())));
    }

    private String itemStackJson(ItemStack stack) {
        if (stack == null) return "null";
        return String.format(
            "{\"item\":\"%s\",\"count\":%d,\"empty\":%s}",
            jsonEscape(String.valueOf(stack.getItem())),
            stack.getCount(),
            stack.isEmpty());
    }

    private String hitJson(BlockHitResult hit) {
        if (hit == null) return "null";
        return String.format(
            "{\"block\":%s,\"loc\":%s,\"dir\":\"%s\"}",
            blockJson(hit.getBlockPos()),
            vecJson(hit.getLocation()),
            jsonEscape(String.valueOf(hit.getDirection())));
    }

    private String dashCaDebugState(LocalPlayer player) {
        return "\"tick\":" + tickCount
            + ",\"phase\":" + dashCaPhase
            + ",\"payload\":\"" + (dashCaPayload == null ? "" : dashCaPayload.name()) + "\""
            + ",\"pathIndex\":" + dashCaPathIndex
            + ",\"pathSize\":" + dashCaPath.size()
            + ",\"actionStep\":" + dashCaActionStep
            + ",\"player\":" + vecJson(player == null ? null : player.position())
            + ",\"selectedSlot\":" + (player == null ? -1 : player.getInventory().getSelectedSlot())
            + ",\"mainHand\":" + itemStackJson(player == null ? null : player.getMainHandItem())
            + ",\"offHand\":" + itemStackJson(player == null ? null : player.getOffhandItem());
    }

    // ====== Extreme Crystal PvP (; key) ======

    private boolean detectDashCaServerRollback(LocalPlayer player) {
        if (dashCaPhase == 0 || dashCaLastSentPos == null) return false;
        if (tickCount <= dashCaLastSentTick || tickCount - dashCaLastSentTick > 10) return false;
        double error = player.position().distanceTo(dashCaLastSentPos);
        if (error <= DASH_CA_ROLLBACK_DISTANCE) return false;
        dashCaRollbackSafeUntilTick = tickCount + DASH_CA_ROLLBACK_SAFE_TICKS;
        if (dashCaActionPos != null) {
            recordDashCaStandFailure(dashCaActionPos);
        }
        // #region agent log
        debugPlacementLog("H3,H4,H5", "CrystalPvpManager.detectDashCaServerRollback", "server corrected dashca position",
            "\"expected\":" + vecJson(dashCaLastSentPos) + ",\"actual\":" + vecJson(player.position())
                + ",\"error\":" + error + ",\"safeUntil\":" + dashCaRollbackSafeUntilTick
                + ",\"phase\":" + dashCaPhase + ",\"payload\":\""
                + (dashCaPayload == null ? "" : dashCaPayload.name()) + "\"");
        // #endregion
        resetDashCaSequence(player);
        extremeTickCounter = 4;
        return true;
    }

    private void tickExtremeMode(Minecraft mc, LocalPlayer player) {
        if (extremeTickCounter > 0) {
            extremeTickCounter--;
            return;
        }
        AABB crystalSearchBox = player.getBoundingBox().inflate(44.0);
        cachedCrystals = player.level().getEntitiesOfClass(EndCrystal.class, crystalSearchBox, Entity::isAlive);
        AABB collidableSearchBox = player.getBoundingBox().inflate(44.0);
        cachedCollidableEntities = player.level().getEntities((Entity) null, collidableSearchBox,
            e -> e.isAlive() && (e instanceof LivingEntity || e instanceof EndCrystal));
        if (extremeMode == ExtremeMode.DASH_CA && detectDashCaServerRollback(player)) {
            return;
        }
        boolean defenseRan = false;
        if (autoDefend) {
            tickAutoDefend(mc, player);
            defenseRan = true;
        }

        LivingEntity target = findExtremeTarget(player);
        if (target == null) {
            if (dashCaPhase != 0) {
                resetDashCaSequence(player);
            }
            return;
        }
        if (tickCount - lastExtremeDebugTick >= 20 || extremeMode == ExtremeMode.DASH_CA) {
            lastExtremeDebugTick = tickCount;
            // #region agent log
            debugPlacementLog("H1,H2,H3,H4,H5", "CrystalPvpManager.tickExtremeMode", "extreme tick state",
                "\"mode\":\"" + extremeMode.label() + "\",\"phase\":" + dashCaPhase
                    + ",\"payload\":\"" + (dashCaPayload == null ? "" : dashCaPayload.name()) + "\""
                    + ",\"target\":" + entityJson(target)
                    + ",\"player\":" + vecJson(player.position())
                    + ",\"speed\":" + dashCaSpeed
                    + ",\"defenseRan\":" + defenseRan);
            // #endregion
        }

        boolean acted = switch (extremeMode) {
            case BLINK_CRYSTAL -> runBlinkCrystal(mc, player, target);
            case ANCHOR_RUSH -> runAnchorRush(mc, player, target);
            case CHAOS_CYCLE -> runChaosCycle(mc, player, target);
            case DASH_CA -> runDashCA(mc, player, target);
            case OFF -> false;
        };
        if (acted) {
            extremeBurstIndex++;
            extremeTickCounter = extremeMode == ExtremeMode.CHAOS_CYCLE || extremeMode == ExtremeMode.DASH_CA ? 0 : 1;
        }
    }

    private LivingEntity findExtremeTarget(LocalPlayer player) {
        double range = extremeMode == ExtremeMode.DASH_CA
            ? (dashCaScramble ? 96.0 : 40.0)
            : 9.0;
        AABB searchBox = player.getBoundingBox().inflate(range);
        List<LivingEntity> targets = player.level().getEntitiesOfClass(LivingEntity.class, searchBox,
            e -> e != player && e.isAlive() && !e.isSpectator());
        return targets.stream()
            .min(Comparator.comparingDouble(e -> e.distanceToSqr(player)))
            .orElse(null);
    }

    private BlockPos findNearbyCrystalBase2D(LocalPlayer player, LivingEntity target) {
        if (target == null) return null;
        BlockPos center = target.blockPosition().below();
        Vec3 targetVec = target.position();
        BlockPos best = null;
        double bestScore = Double.NEGATIVE_INFINITY;
        int checked = 0;
        int rejectedPlacement = 0;
        int rejectedEntity = 0;
        int rejectedDamage = 0;
        int rejectedSelfDamage = 0;

        for (int dx = -4; dx <= 4; dx++) {
            for (int dz = -4; dz <= 4; dz++) {
                if (dx * dx + dz * dz > 16) continue;
                for (int dy = -1; dy <= 1; dy++) {
                    BlockPos pos = center.offset(dx, dy, dz);
                    checked++;
                    if (isDashCaActionTemporarilyBlocked(pos)) {
                        rejectedPlacement++;
                        continue;
                    }
                    if (!canPlaceCrystal(pos, player)) {
                        rejectedPlacement++;
                        continue;
                    }
                    if (!hasCrystalEntityClearance(pos, target)) {
                        rejectedEntity++;
                        continue;
                    }
                    Vec3 explosion = new Vec3(pos.getX() + 0.5, pos.getY() + 1.0, pos.getZ() + 0.5);
                    double targetDamage = calculateDamage(explosion, target);
                    double selfDamage = calculateDamage(explosion, player);
                    double effectiveMinDmg = (facePlace && target.getHealth() <= facePlaceHealth) ? 1.5 : minDamage;
                    if (targetDamage < effectiveMinDmg) {
                        rejectedDamage++;
                        continue;
                    }
                    if (selfDamage > maxSelfDamage || (antiSuicide && selfDamage >= player.getHealth() + player.getAbsorptionAmount())) {
                        rejectedSelfDamage++;
                        continue;
                    }
                    double dist = explosion.distanceTo(targetVec);
                    double score = targetDamage * 2.0 - selfDamage * 0.75 - dist + (dy == 0 ? 2.0 : 0.0);
                    if (score > bestScore) {
                        bestScore = score;
                        best = pos;
                    }
                }
            }
        }
        if (extremeMode == ExtremeMode.DASH_CA) {
            // #region agent log
            debugPlacementLog("H1,H2", "CrystalPvpManager.findNearbyCrystalBase2D", "crystal candidate summary",
                "\"checked\":" + checked + ",\"rejectedPlacement\":" + rejectedPlacement
                    + ",\"rejectedEntity\":" + rejectedEntity
                    + ",\"rejectedDamage\":" + rejectedDamage
                    + ",\"rejectedSelfDamage\":" + rejectedSelfDamage
                    + ",\"best\":" + blockJson(best)
                    + ",\"target\":" + entityJson(target));
            // #endregion
        }
        return best;
    }

    private List<CrystalCandidate> findExtremeCrystalCandidates(LocalPlayer player, LivingEntity target) {
        if (target == null) return List.of();
        BlockPos center = target.blockPosition().below();
        Vec3 targetVec = target.position();
        List<CrystalCandidate> candidates = new ArrayList<>();

        for (int dx = -4; dx <= 4; dx++) {
            for (int dz = -4; dz <= 4; dz++) {
                if (dx * dx + dz * dz > 16) continue;
                for (int dy = -1; dy <= 1; dy++) {
                    BlockPos pos = center.offset(dx, dy, dz);
                    if (isDashCaActionTemporarilyBlocked(pos)) continue;
                    if (!canPlaceCrystal(pos, player)) continue;
                    if (!hasCrystalEntityClearance(pos, target)) continue;

                    Vec3 explosion = new Vec3(pos.getX() + 0.5, pos.getY() + 1.0, pos.getZ() + 0.5);
                    double targetDamage = calculateDamage(explosion, target);
                    double selfDamage = calculateDamage(explosion, player);
                    double effectiveMinDmg = (facePlace && target.getHealth() <= facePlaceHealth) ? 1.5 : minDamage;
                    if (targetDamage < effectiveMinDmg) continue;
                    if (selfDamage > maxSelfDamage || (antiSuicide && selfDamage >= player.getHealth() + player.getAbsorptionAmount())) {
                        continue;
                    }

                    double dist = explosion.distanceTo(targetVec);
                    double score = targetDamage * 2.0 - selfDamage * 0.75 - dist + (dy == 0 ? 2.0 : 0.0);
                    candidates.add(new CrystalCandidate(pos, score));
                }
            }
        }
        candidates.sort(Comparator.comparingDouble(CrystalCandidate::score).reversed());
        return candidates;
    }

    private BlockPos findExtremeAnchorPos(LocalPlayer player, LivingEntity target) {
        List<AnchorCandidate> candidates = findExtremeAnchorCandidates(player, target);
        return candidates.isEmpty() ? null : candidates.get(0).pos();
    }

    private List<AnchorCandidate> findExtremeAnchorCandidates(LocalPlayer player, LivingEntity target) {
        if (target == null) return List.of();
        if (findAnchorDetonatorSlot(player) == -1) {
            debugPlacementLog("ROLLBACK_ACTION", "CrystalPvpManager.findExtremeAnchorCandidates", "skipping anchor candidates without detonator",
                dashCaDebugState(player));
            return List.of();
        }
        BlockPos center = target.blockPosition();
        Vec3 targetVec = target.position();
        List<AnchorCandidate> candidates = new ArrayList<>();
        int checked = 0;
        int rejectedBlocked = 0;
        int rejectedPlacement = 0;
        int rejectedEntity = 0;
        int rejectedDamage = 0;
        int rejectedSelfDamage = 0;

        for (int dx = -2; dx <= 2; dx++) {
            for (int dz = -2; dz <= 2; dz++) {
                for (int dy = -1; dy <= 1; dy++) {
                    BlockPos pos = center.offset(dx, dy, dz);
                    checked++;
                    if (isDashCaActionTemporarilyBlocked(pos)) {
                        rejectedBlocked++;
                        continue;
                    }
                    if (isExtremeAnchorTemporarilyBlocked(pos)) {
                        rejectedBlocked++;
                        continue;
                    }
                    if (!canPlaceAnchorAt(pos, player)) {
                        rejectedPlacement++;
                        continue;
                    }
                    if (!hasAnchorEntityClearance(pos, target)) {
                        rejectedEntity++;
                        continue;
                    }
                    Vec3 anchorCenter = Vec3.atCenterOf(pos);
                    double targetDamage = calculateAnchorDamage(anchorCenter, target);
                    double selfDamage = estimateAnchorSelfDamage(player.position().distanceTo(anchorCenter), true);
                    double effectiveMinDmg = (facePlace && target.getHealth() <= facePlaceHealth) ? 1.5 : minDamage;
                    if (targetDamage < effectiveMinDmg) {
                        rejectedDamage++;
                        continue;
                    }
                    if (selfDamage > maxSelfDamage || (antiSuicide && selfDamage >= player.getHealth() + player.getAbsorptionAmount())) {
                        rejectedSelfDamage++;
                        continue;
                    }
                    double score = targetDamage * 2.0 - selfDamage * 0.75 - anchorCenter.distanceTo(targetVec);
                    candidates.add(new AnchorCandidate(pos, score));
                }
            }
        }
        candidates.sort(Comparator.comparingDouble(AnchorCandidate::score).reversed());
        if (extremeMode == ExtremeMode.DASH_CA) {
            // #region agent log
            debugPlacementLog("H1,H2,H5", "CrystalPvpManager.findExtremeAnchorPos", "anchor candidate summary",
                "\"checked\":" + checked + ",\"rejectedBlocked\":" + rejectedBlocked
                    + ",\"rejectedPlacement\":" + rejectedPlacement + ",\"rejectedEntity\":" + rejectedEntity
                    + ",\"rejectedDamage\":" + rejectedDamage
                    + ",\"rejectedSelfDamage\":" + rejectedSelfDamage
                    + ",\"best\":" + blockJson(candidates.isEmpty() ? null : candidates.get(0).pos())
                    + ",\"candidateCount\":" + candidates.size()
                    + ",\"target\":" + entityJson(target));
            // #endregion
        }
        return candidates;
    }

    private boolean canPlaceAnchorAt(BlockPos pos, LocalPlayer player) {
        var level = player.level();
        var state = level.getBlockState(pos);
        if (state.is(Blocks.FIRE) || state.is(Blocks.SOUL_FIRE)) return false;
        var belowState = level.getBlockState(pos.below());
        if (belowState.is(Blocks.FIRE) || belowState.is(Blocks.SOUL_FIRE)) return false;
        if (!state.getCollisionShape(level, pos).isEmpty()) return false;
        if (!isBlockEntityFree(pos, level)) return false;
        if (belowState.getCollisionShape(level, pos.below()).isEmpty()) return false;
        return findPlaceFace(pos, player) != null;
    }

    private boolean hasCrystalEntityClearance(BlockPos base, LivingEntity target) {
        if (target == null) return false;
        AABB crystalArea = new AABB(
            base.getX() - 0.5, base.getY() + 1.0, base.getZ() - 0.5,
            base.getX() + 1.5, base.getY() + 3.0, base.getZ() + 1.5
        ).inflate(0.20);
        return !target.getBoundingBox().intersects(crystalArea);
    }

    private boolean hasAnchorEntityClearance(BlockPos anchorPos, LivingEntity target) {
        if (target == null) return false;
        AABB anchorArea = new AABB(anchorPos).inflate(0.20);
        return !target.getBoundingBox().intersects(anchorArea);
    }

    private boolean isExtremeAnchorTemporarilyBlocked(BlockPos pos) {
        Integer until = failedAnchorUntilTicks.get(pos);
        if (until == null) return false;
        if (tickCount <= until) return true;
        failedAnchorUntilTicks.remove(pos);
        failedAnchorAttempts.remove(pos);
        return false;
    }

    private void recordExtremeAnchorFailure(BlockPos pos) {
        int attempts = failedAnchorAttempts.getOrDefault(pos, 0) + 1;
        failedAnchorAttempts.put(pos, attempts);
        if (attempts >= 2) {
            failedAnchorUntilTicks.put(pos, tickCount + 100);
            Mcclient.LOGGER.debug("DashCA skipped anchor position {} after repeated placement failures", pos);
        }
    }

    private void recordExtremeAnchorSuccess(BlockPos pos) {
        failedAnchorAttempts.remove(pos);
        failedAnchorUntilTicks.remove(pos);
    }

    private boolean runBlinkCrystal(Minecraft mc, LocalPlayer player, LivingEntity target) {
        BlockPos base = findNearbyCrystalBase2D(player, target);
        if (base == null) return runAnchorRush(mc, player, target);
        return withExtremeBlink(player, target, crystalInteractionPoint(base), () -> {
            boolean placed = placeExtremeCrystal(mc, player, base);
            breakExtremeCrystalNearBase(mc, player, base);
            return placed;
        });
    }

    private boolean runAnchorRush(Minecraft mc, LocalPlayer player, LivingEntity target) {
        BlockPos anchorPos = findExtremeAnchorPos(player, target);
        if (anchorPos == null) return false;
        return withExtremeBlink(player, target, Vec3.atCenterOf(anchorPos), () -> placeChargeAndDetonateAnchor(mc, player, anchorPos));
    }

    private boolean runChaosCycle(Minecraft mc, LocalPlayer player, LivingEntity target) {
        boolean preferAnchor = (extremeBurstIndex & 1) == 1;
        BlockPos base = findNearbyCrystalBase2D(player, target);
        if (!preferAnchor && base != null) {
            return withExtremeBlink(player, target, crystalInteractionPoint(base), () -> {
                boolean placed = placeExtremeCrystal(mc, player, base);
                breakExtremeCrystalNearBase(mc, player, base);
                return placed;
            });
        }
        if (runAnchorRush(mc, player, target)) return true;
        if (base != null) {
            return withExtremeBlink(player, target, crystalInteractionPoint(base), () -> {
                boolean placed = placeExtremeCrystal(mc, player, base);
                breakExtremeCrystalNearBase(mc, player, base);
                return placed;
            });
        }
        return false;
    }

    private boolean runDashCA(Minecraft mc, LocalPlayer player, LivingEntity target) {
        if (dashCaPhase != 0) {
            return tickDashCaSequence(mc, player);
        }
        if (isTargetEnclosed(target, player)) {
            if (player.distanceTo(target) <= MELEE_RANGE + 0.35) {
                return tryMeleeAttack(mc, player, target, true);
            }
            return followDashCaEnclosedApproachPath(player, target);
        }
        if (isDashCaClose(player, target)) {
            if (runChaosCycle(mc, player, target)) {
                return true;
            }
        }
        DashCaAttackPlan attackPlan = findBestDashCaAttackPlan(player, target);
        if (attackPlan != null) {
            return startDashCaSequence(
                player,
                target,
                attackPlan.actionPos(),
                attackPlan.blockPos(),
                attackPlan.payload(),
                attackPlan.path()
            );
        }
        return followDashCaApproachPath(player, target);
    }

    private DashCaAttackPlan findBestDashCaAttackPlan(LocalPlayer player, LivingEntity target) {
        DashCaAttackPlan best = null;
        int crystalChecked = 0;
        for (CrystalCandidate crystal : findExtremeCrystalCandidates(player, target)) {
            if (crystalChecked++ >= DASH_CA_CRYSTAL_ROUTE_CHECKS) break;
            DashCaRoute route = findReachableDashCaRoute(player, target, crystalInteractionPoint(crystal.pos()));
            if (route == null) continue;
            if (!canReachHitFrom(route.actionPos(), crystalHitResult(crystal.pos()), DASH_CA_PLAN_REACH)) continue;
            double score = crystal.score() - pathDistance(player.position(), route.path()) * 0.03;
            if (best == null || score > best.score()) {
                best = new DashCaAttackPlan(crystal.pos(), route.actionPos(), route.path(), DashCaPayload.CRYSTAL, score);
            }
        }

        int anchorChecked = 0;
        int standChecked = 0;
        for (AnchorCandidate anchor : findExtremeAnchorCandidates(player, target)) {
            if (anchorChecked++ >= DASH_CA_ANCHOR_CHECKS) break;
            Vec3 interactionPoint = Vec3.atCenterOf(anchor.pos());
            List<StandCandidate> stands = findExtremeStandCandidates(player, target, interactionPoint);
            for (StandCandidate stand : stands) {
                if (standChecked++ >= DASH_CA_ANCHOR_STAND_CHECKS) break;
                if (isDashCaStandTemporarilyBlocked(stand.position())) continue;
                List<Vec3> path = findDashPath(player, player.position(), stand.position());
                if (path.isEmpty()) continue;
                Vec3 actionPos = path.get(path.size() - 1);
                double reach = eyeAt(actionPos).distanceTo(interactionPoint);
                if (reach < 1.5 || reach > DASH_CA_PLAN_REACH) continue;
                double actionSelfDamage = estimateAnchorSelfDamage(actionPos.distanceTo(interactionPoint), true);
                if (actionSelfDamage > maxSelfDamage || (antiSuicide && actionSelfDamage >= player.getHealth() + player.getAbsorptionAmount())) {
                    continue;
                }
                double score = anchor.score() - actionSelfDamage * 0.5 - pathDistance(player.position(), path) * 0.03;
                if (best == null || score > best.score()) {
                    best = new DashCaAttackPlan(anchor.pos(), actionPos, path, DashCaPayload.ANCHOR, score);
                }
            }
        }

        if (best != null) {
            // #region agent log
            debugPlacementLog("H1,H2,H3,H5", "CrystalPvpManager.findBestDashCaAttackPlan", "dashca unified attack plan selected",
                "\"payload\":\"" + best.payload().name() + "\",\"block\":" + blockJson(best.blockPos())
                    + ",\"actionPos\":" + vecJson(best.actionPos()) + ",\"pathSize\":" + best.path().size()
                    + ",\"score\":" + best.score());
            // #endregion
        }
        return best;
    }

    private double pathDistance(Vec3 from, List<Vec3> path) {
        if (path.isEmpty()) return 0.0;
        double distance = from.distanceTo(path.get(0));
        for (int i = 1; i < path.size(); i++) {
            distance += path.get(i - 1).distanceTo(path.get(i));
        }
        return distance;
    }

    private boolean sendExtremeBlinkPath(LocalPlayer player, Vec3 from, Vec3 to) {
        if (isDashRouteClear(player, from, to)) {
            // #region agent log
            debugPlacementLog("ROLLBACK_BLINK", "CrystalPvpManager.sendExtremeBlinkPath", "direct blink route clear",
                "\"from\":" + vecJson(from) + ",\"to\":" + vecJson(to)
                    + ",\"distance\":" + from.distanceTo(to)
                    + "," + dashCaDebugState(player));
            // #endregion
            sendExtremePosition(player, to.x, to.y, to.z);
            return true;
        }
        List<Vec3> path = findDashPath(player, from, to);
        // #region agent log
        debugPlacementLog("ROLLBACK_BLINK", "CrystalPvpManager.sendExtremeBlinkPath", "direct blink blocked, trying astar",
            "\"from\":" + vecJson(from) + ",\"to\":" + vecJson(to)
                + ",\"distance\":" + from.distanceTo(to)
                + ",\"pathSize\":" + path.size()
                + "," + dashCaDebugState(player));
        // #endregion
        if (path.isEmpty()) {
            // #region agent log
            debugPlacementLog("ROLLBACK_BLINK", "CrystalPvpManager.sendExtremeBlinkPath", "astar blink path empty",
                "\"from\":" + vecJson(from) + ",\"to\":" + vecJson(to)
                    + "," + dashCaDebugState(player));
            // #endregion
            return false;
        }
        for (Vec3 waypoint : path) {
            while (true) {
                Vec3 current = player.position();
                Vec3 delta = waypoint.subtract(current);
                double distance = delta.length();
                if (distance <= 0.05) break;
                double stepDistance = Math.min(distance, dashCaMaxPacketStep());
                Vec3 next = current.add(delta.normalize().scale(stepDistance));
                if (!isDashRouteClear(player, current, next)) {
                    recordDashCaStandFailure(waypoint);
                    // #region agent log
                    debugPlacementLog("ROLLBACK_BLINK", "CrystalPvpManager.sendExtremeBlinkPath", "astar blink segment blocked",
                        "\"current\":" + vecJson(current) + ",\"waypoint\":" + vecJson(waypoint)
                            + ",\"next\":" + vecJson(next) + ",\"stepDistance\":" + stepDistance
                            + "," + dashCaDebugState(player));
                    // #endregion
                    return false;
                }
                // #region agent log
                debugPlacementLog("ROLLBACK_BLINK", "CrystalPvpManager.sendExtremeBlinkPath", "astar blink segment move",
                    "\"current\":" + vecJson(current) + ",\"waypoint\":" + vecJson(waypoint)
                        + ",\"next\":" + vecJson(next) + ",\"stepDistance\":" + stepDistance
                        + "," + dashCaDebugState(player));
                // #endregion
                sendExtremePosition(player, next.x, next.y, next.z);
                if (stepDistance + 0.001 >= distance) break;
            }
        }
        while (player.position().distanceTo(to) > 0.05) {
            Vec3 current = player.position();
            if (!isDashRouteClear(player, current, to)) {
                boolean closeEnough = current.distanceTo(to) <= 0.25;
                // #region agent log
                debugPlacementLog("ROLLBACK_BLINK", "CrystalPvpManager.sendExtremeBlinkPath", "exact blink finish route blocked",
                    "\"current\":" + vecJson(current) + ",\"to\":" + vecJson(to)
                        + ",\"closeEnough\":" + closeEnough
                        + "," + dashCaDebugState(player));
                // #endregion
                return closeEnough;
            }
            Vec3 delta = to.subtract(current);
            double distance = delta.length();
            double stepDistance = Math.min(distance, dashCaMaxPacketStep());
            Vec3 next = current.add(delta.normalize().scale(stepDistance));
            // #region agent log
            debugPlacementLog("ROLLBACK_BLINK", "CrystalPvpManager.sendExtremeBlinkPath", "exact blink finish move",
                "\"current\":" + vecJson(current) + ",\"to\":" + vecJson(to)
                    + ",\"next\":" + vecJson(next) + ",\"stepDistance\":" + stepDistance
                    + "," + dashCaDebugState(player));
            // #endregion
            sendExtremePosition(player, next.x, next.y, next.z);
        }
        return true;
    }

    private boolean withExtremeBlink(LocalPlayer player, LivingEntity target, Vec3 interactionPoint, java.util.function.BooleanSupplier action) {
        Vec3 oldPos = player.position();
        float oldYaw = player.getYRot();
        float oldPitch = player.getXRot();
        int oldSlot = player.getInventory().getSelectedSlot();
        Vec3 blinkPos = findExtremeStandPos(player, target, interactionPoint);
        // #region agent log
        debugPlacementLog("ROLLBACK_BLINK", "CrystalPvpManager.withExtremeBlink", "blink sequence selected",
            "\"oldPos\":" + vecJson(oldPos) + ",\"blinkPos\":" + vecJson(blinkPos)
                + ",\"interaction\":" + vecJson(interactionPoint)
                + ",\"target\":" + entityJson(target)
                + "," + dashCaDebugState(player));
        // #endregion
        if (blinkPos == null) return false;
        if (!sendExtremeBlinkPath(player, oldPos, blinkPos)) {
            recordDashCaStandFailure(blinkPos);
            // #region agent log
            debugPlacementLog("ROLLBACK_BLINK", "CrystalPvpManager.withExtremeBlink", "blink path failed before action",
                "\"oldPos\":" + vecJson(oldPos) + ",\"blinkPos\":" + vecJson(blinkPos)
                    + ",\"interaction\":" + vecJson(interactionPoint)
                    + "," + dashCaDebugState(player));
            // #endregion
            return false;
        }
        try {
            lookAtEntity(player, target);
            sendExtremeRotation(player);
            boolean result = action.getAsBoolean();
            // #region agent log
            debugPlacementLog("ROLLBACK_BLINK", "CrystalPvpManager.withExtremeBlink", "blink action returned",
                "\"result\":" + result + ",\"oldPos\":" + vecJson(oldPos)
                    + ",\"currentPos\":" + vecJson(player.position())
                    + ",\"interaction\":" + vecJson(interactionPoint)
                    + "," + dashCaDebugState(player));
            // #endregion
            return result;
        } finally {
            if (!sendExtremeBlinkPath(player, player.position(), oldPos)) {
                recordDashCaStandFailure(oldPos);
                // #region agent log
                debugPlacementLog("ROLLBACK_BLINK", "CrystalPvpManager.withExtremeBlink", "blink return path failed",
                    "\"currentPos\":" + vecJson(player.position()) + ",\"oldPos\":" + vecJson(oldPos)
                        + "," + dashCaDebugState(player));
                // #endregion
            }
            player.setYRot(oldYaw);
            player.setXRot(oldPitch);
            selectHotbarSlot(player, oldSlot);
        }
    }

    private boolean startDashCaSequence(LocalPlayer player, LivingEntity target, Vec3 interactionPoint, BlockPos blockPos, DashCaPayload payload) {
        DashCaRoute route = findReachableDashCaRoute(player, target, interactionPoint);
        if (route == null) {
            // #region agent log
            debugPlacementLog("H1,H3", "CrystalPvpManager.startDashCaSequence", "dashca no reachable stand position",
                "\"payload\":\"" + payload.name() + "\",\"block\":" + blockJson(blockPos)
                    + ",\"interaction\":" + vecJson(interactionPoint) + ",\"target\":" + entityJson(target));
            // #endregion
            return false;
        }
        return startDashCaSequence(player, target, route.actionPos(), blockPos, payload, route.path());
    }

    private boolean startDashCaSequence(LocalPlayer player, LivingEntity target, Vec3 actionPos, BlockPos blockPos, DashCaPayload payload, List<Vec3> path) {
        // #region agent log
        debugPlacementLog("H3,H4", "CrystalPvpManager.startDashCaSequence", "dashca sequence started",
            "\"payload\":\"" + payload.name() + "\",\"block\":" + blockJson(blockPos)
                + ",\"from\":" + vecJson(player.position()) + ",\"actionPos\":" + vecJson(actionPos)
                + ",\"pathSize\":" + path.size());
        // #endregion
        dashCaOrigin = player.position();
        dashCaActionPos = actionPos;
        dashCaBlockPos = blockPos;
        dashCaPayload = payload;
        dashCaTarget = target;
        setDashCaPath(path);
        dashCaActionStep = 0;
        dashCaOldYaw = player.getYRot();
        dashCaOldPitch = player.getXRot();
        dashCaOldSlot = player.getInventory().getSelectedSlot();
        dashCaPhase = 1;
        return dashCaFollowPath(player);
    }

    private boolean tickDashCaSequence(Minecraft mc, LocalPlayer player) {
        if (dashCaPhase == 4) {
            if (dashCaTarget == null || !dashCaTarget.isAlive()) {
                resetDashCaSequence(player);
                return false;
            }
            if (dashCaFollowPath(player)) {
                resetDashCaSequence(player);
            }
            return true;
        }
        if (dashCaActionPos == null || dashCaOrigin == null || dashCaBlockPos == null || dashCaPayload == null) {
            resetDashCaSequence(player);
            return false;
        }
        if (dashCaTarget == null || !dashCaTarget.isAlive()) {
            resetDashCaSequence(player);
            return false;
        }
        if (dashCaPhase == 1 && isDashCaClose(player, dashCaTarget)) {
            LivingEntity closeTarget = dashCaTarget;
            resetDashCaSequence(player);
            return closeTarget != null && closeTarget.isAlive() && isDashCaClose(player, closeTarget)
                ? runChaosCycle(mc, player, closeTarget)
                : false;
        }
        if (dashCaPhase == 1) {
            if (dashCaFollowPath(player)) {
                // #region agent log
                debugPlacementLog("ROLLBACK_PHASE", "CrystalPvpManager.tickDashCaSequence", "dashca reached action path",
                    "\"actionPos\":" + vecJson(dashCaActionPos) + "," + dashCaDebugState(player));
                // #endregion
                dashCaPhase = 2;
            }
            return true;
        }
        if (dashCaPhase == 2) {
            if (dashCaTarget != null && dashCaTarget.isAlive()) {
                lookAtEntity(player, dashCaTarget);
                sendExtremeRotation(player);
            }
            if (tickCount - dashCaLastSentTick < DASH_CA_ACTION_SETTLE_TICKS) {
                // #region agent log
                debugPlacementLog("ROLLBACK_PHASE", "CrystalPvpManager.tickDashCaSequence", "dashca waiting action settle",
                    "\"ticksSinceLastMove\":" + (tickCount - dashCaLastSentTick)
                        + ",\"settleTicks\":" + DASH_CA_ACTION_SETTLE_TICKS
                        + "," + dashCaDebugState(player));
                // #endregion
                return true;
            }
            if (tickDashCaAction(mc, player)) {
                dashCaPhase = 3;
                setDashCaPath(findDashPath(player, player.position(), dashCaOrigin));
                if (dashCaPath.isEmpty()) {
                    resetDashCaSequence(player);
                }
            }
            return true;
        }
        if (dashCaPhase == 3) {
            if (dashCaFollowPath(player)) {
                restoreDashCaState(player);
                resetDashCaSequence(player);
            }
            return true;
        }
        resetDashCaSequence(player);
        return false;
    }

    private boolean dashCaFollowPath(LocalPlayer player) {
        if (dashCaPathIndex >= dashCaPath.size()) return true;
        double remaining = dashCaMovementBudget(player);
        // #region agent log
        debugPlacementLog("ROLLBACK_MOVE", "CrystalPvpManager.dashCaFollowPath", "dash path follow start",
            "\"remainingBudget\":" + remaining + ",\"maxPacketStep\":" + dashCaMaxPacketStep()
                + ",\"nextTarget\":" + vecJson(dashCaPath.get(dashCaPathIndex))
                + "," + dashCaDebugState(player));
        // #endregion
        while (dashCaPathIndex < dashCaPath.size() && remaining > 0.0) {
            Vec3 target = dashCaPath.get(dashCaPathIndex);
            double distance = player.position().distanceTo(target);
            Vec3 from = player.position();
            Vec3 delta = target.subtract(from);
            if (delta.lengthSqr() <= 0.0001) {
                dashCaPathIndex++;
                continue;
            }
            double stepDistance = Math.min(distance, Math.min(remaining, dashCaMaxPacketStep()));
            Vec3 next = from.add(delta.normalize().scale(stepDistance));
            if (!isDashRouteClear(player, from, next)) {
                recordDashCaStandFailure(target);
                // #region agent log
                debugPlacementLog("ROLLBACK_MOVE", "CrystalPvpManager.dashCaFollowPath", "dash path segment blocked before send",
                    "\"from\":" + vecJson(from) + ",\"pathTarget\":" + vecJson(target)
                        + ",\"next\":" + vecJson(next) + ",\"stepDistance\":" + stepDistance
                        + "," + dashCaDebugState(player));
                // #endregion
                resetDashCaSequence(player);
                return false;
            }
            // #region agent log
            debugPlacementLog("ROLLBACK_MOVE", "CrystalPvpManager.dashCaFollowPath", "dash path segment send",
                "\"from\":" + vecJson(from) + ",\"pathTarget\":" + vecJson(target)
                    + ",\"next\":" + vecJson(next) + ",\"distanceToTarget\":" + distance
                    + ",\"stepDistance\":" + stepDistance + ",\"remainingBefore\":" + remaining
                    + "," + dashCaDebugState(player));
            // #endregion
            sendExtremePosition(player, next.x, next.y, next.z);
            remaining -= Math.max(stepDistance, 0.05);
            if (stepDistance + 0.001 >= distance) {
                dashCaPathIndex++;
            } else {
                break;
            }
        }
        return dashCaPathIndex >= dashCaPath.size();
    }

    private double dashCaMovementBudget(LocalPlayer player) {
        if (dashCaScramble) {
            return 10.0;
        }
        double budget = Math.max(0.25, dashCaSpeed);
        if (dashCaAverageSpeed > 0.0) {
            double multiplier = 0.15 + Math.random() * 1.70;
            budget = Math.max(0.25, Math.min(10.0, dashCaAverageSpeed * multiplier));
        }
        if (dashCaMinTravelTicks > 0 && player != null && !dashCaPath.isEmpty()) {
            int elapsed = Math.max(0, tickCount - dashCaPathStartTick);
            int remainingTicks = dashCaMinTravelTicks - elapsed;
            if (remainingTicks > 0) {
                double distance = remainingDashCaPathDistance(player.position());
                budget = Math.min(budget, Math.max(0.05, distance / remainingTicks));
            }
        }
        return budget;
    }

    private double dashCaMaxPacketStep() {
        if (tickCount <= dashCaRollbackSafeUntilTick) {
            return DASH_CA_SERVER_SAFE_PACKET_STEP;
        }
        return dashCaScramble ? DASH_CA_SCRAMBLE_PACKET_STEP : DASH_CA_SERVER_SAFE_PACKET_STEP;
    }

    private double remainingDashCaPathDistance(Vec3 from) {
        if (dashCaPathIndex >= dashCaPath.size()) return 0.0;
        double distance = from.distanceTo(dashCaPath.get(dashCaPathIndex));
        for (int i = dashCaPathIndex + 1; i < dashCaPath.size(); i++) {
            distance += dashCaPath.get(i - 1).distanceTo(dashCaPath.get(i));
        }
        return distance;
    }

    private boolean isDashCaActionStillValid(LocalPlayer player) {
        if (player == null || dashCaBlockPos == null || dashCaPayload == null) {
            // #region agent log
            debugPlacementLog("ROLLBACK_ACTION", "CrystalPvpManager.isDashCaActionStillValid", "action invalid missing state",
                "\"block\":" + blockJson(dashCaBlockPos)
                    + ",\"payload\":\"" + (dashCaPayload == null ? "" : dashCaPayload.name()) + "\""
                    + "," + dashCaDebugState(player));
            // #endregion
            return false;
        }
        if (dashCaPayload == DashCaPayload.CRYSTAL) {
            if (!canPlaceCrystal(dashCaBlockPos, player)) {
                // #region agent log
                debugPlacementLog("ROLLBACK_ACTION", "CrystalPvpManager.isDashCaActionStillValid", "crystal action invalid canPlace false",
                    "\"block\":" + blockJson(dashCaBlockPos)
                        + ",\"blockState\":\"" + jsonEscape(String.valueOf(player.level().getBlockState(dashCaBlockPos))) + "\""
                        + ",\"aboveState\":\"" + jsonEscape(String.valueOf(player.level().getBlockState(dashCaBlockPos.above()))) + "\""
                        + ",\"above2State\":\"" + jsonEscape(String.valueOf(player.level().getBlockState(dashCaBlockPos.above(2)))) + "\""
                        + "," + dashCaDebugState(player));
                // #endregion
                return false;
            }
            BlockHitResult hit = crystalHitResult(dashCaBlockPos);
            boolean reachable = canReachHit(player, hit);
            if (!reachable) {
                // #region agent log
                debugPlacementLog("ROLLBACK_ACTION", "CrystalPvpManager.isDashCaActionStillValid", "crystal action invalid reach",
                    "\"hit\":" + hitJson(hit)
                        + ",\"eye\":" + vecJson(player.getEyePosition(1.0f))
                        + ",\"reach\":" + player.getEyePosition(1.0f).distanceTo(hit.getLocation())
                        + "," + dashCaDebugState(player));
                // #endregion
            }
            return reachable;
        }
        if (dashCaPayload == DashCaPayload.ANCHOR) {
            if (dashCaActionStep == 0) {
                if (!canPlaceAnchorAt(dashCaBlockPos, player)) {
                    // #region agent log
                    debugPlacementLog("ROLLBACK_ACTION", "CrystalPvpManager.isDashCaActionStillValid", "anchor place invalid canPlace false",
                        "\"block\":" + blockJson(dashCaBlockPos)
                            + ",\"blockState\":\"" + jsonEscape(String.valueOf(player.level().getBlockState(dashCaBlockPos))) + "\""
                            + ",\"belowState\":\"" + jsonEscape(String.valueOf(player.level().getBlockState(dashCaBlockPos.below()))) + "\""
                            + "," + dashCaDebugState(player));
                    // #endregion
                    return false;
                }
                BlockHitResult hit = blockPlaceHitResult(dashCaBlockPos, player);
                boolean reachable = hit != null && canReachHit(player, hit);
                if (!reachable) {
                    // #region agent log
                    debugPlacementLog("ROLLBACK_ACTION", "CrystalPvpManager.isDashCaActionStillValid", "anchor place invalid hit or reach",
                        "\"hit\":" + hitJson(hit)
                            + ",\"eye\":" + vecJson(player.getEyePosition(1.0f))
                            + ",\"reach\":" + (hit == null ? -1.0 : player.getEyePosition(1.0f).distanceTo(hit.getLocation()))
                            + "," + dashCaDebugState(player));
                    // #endregion
                }
                return reachable;
            }
            if (!player.level().getBlockState(dashCaBlockPos).is(Blocks.RESPAWN_ANCHOR)) {
                // #region agent log
                debugPlacementLog("ROLLBACK_ACTION", "CrystalPvpManager.isDashCaActionStillValid", "anchor action invalid missing anchor block",
                    "\"block\":" + blockJson(dashCaBlockPos)
                        + ",\"blockState\":\"" + jsonEscape(String.valueOf(player.level().getBlockState(dashCaBlockPos))) + "\""
                        + "," + dashCaDebugState(player));
                // #endregion
                return false;
            }
            BlockHitResult hit = anchorHitResult(player, dashCaBlockPos);
            boolean reachable = canReachHit(player, hit);
            if (!reachable) {
                // #region agent log
                debugPlacementLog("ROLLBACK_ACTION", "CrystalPvpManager.isDashCaActionStillValid", "anchor action invalid reach",
                    "\"hit\":" + hitJson(hit)
                        + ",\"eye\":" + vecJson(player.getEyePosition(1.0f))
                        + ",\"reach\":" + player.getEyePosition(1.0f).distanceTo(hit.getLocation())
                        + "," + dashCaDebugState(player));
                // #endregion
            }
            return reachable;
        }
        return false;
    }

    private boolean canReachHit(LocalPlayer player, BlockHitResult hit) {
        return player != null && canReachHitFrom(player.position(), hit, DASH_CA_ACTION_REACH);
    }

    private boolean canReachHitFrom(Vec3 feet, BlockHitResult hit, double maxReach) {
        return feet != null && hit != null && eyeAt(feet).distanceTo(hit.getLocation()) <= maxReach;
    }

    private boolean tickDashCaAction(Minecraft mc, LocalPlayer player) {
        if (dashCaPayload == DashCaPayload.CRYSTAL) {
            if (dashCaActionStep == 0) {
                if (!isDashCaActionStillValid(player)) {
                    recordDashCaActionFailure();
                    return true;
                }
                boolean placed = placeExtremeCrystal(mc, player, dashCaBlockPos);
                // #region agent log
                debugPlacementLog("H4,H5", "CrystalPvpManager.tickDashCaAction", "dashca crystal place step",
                    "\"block\":" + blockJson(dashCaBlockPos) + ",\"placedReturn\":" + placed
                        + ",\"player\":" + vecJson(player.position()) + ",\"mainHand\":\""
                        + jsonEscape(String.valueOf(player.getMainHandItem())) + "\"");
                // #endregion
                if (!placed) {
                    recordDashCaActionFailure();
                    return true;
                }
                dashCaActionStep++;
                return false;
            }
            if (dashCaActionStep == 1) {
                breakExtremeCrystalNearBase(mc, player, dashCaBlockPos);
                dashCaActionStep++;
                return true;
            }
            return true;
        }
        if (dashCaPayload == DashCaPayload.ANCHOR) {
            if (dashCaActionStep == 0) {
                if (!isDashCaActionStillValid(player)) {
                    recordDashCaActionFailure();
                    return true;
                }
                boolean placed = placeExtremeAnchorBlock(mc, player, dashCaBlockPos);
                // #region agent log
                debugPlacementLog("H4,H5", "CrystalPvpManager.tickDashCaAction", "dashca anchor place step",
                    "\"block\":" + blockJson(dashCaBlockPos) + ",\"placedReturn\":" + placed
                        + ",\"state\":\"" + jsonEscape(String.valueOf(player.level().getBlockState(dashCaBlockPos))) + "\""
                        + ",\"player\":" + vecJson(player.position()) + ",\"mainHand\":\""
                        + jsonEscape(String.valueOf(player.getMainHandItem())) + "\"");
                // #endregion
                if (!placed) {
                    recordDashCaActionFailure();
                    return true;
                }
                dashCaActionStep++;
                return false;
            }
            if (dashCaActionStep == 1) {
                if (!isDashCaActionStillValid(player)) {
                    recordDashCaActionFailure();
                    return true;
                }
                boolean charged = chargeExtremeAnchor(mc, player, dashCaBlockPos);
                // #region agent log
                debugPlacementLog("H4,H5", "CrystalPvpManager.tickDashCaAction", "dashca anchor charge step",
                    "\"block\":" + blockJson(dashCaBlockPos) + ",\"chargedReturn\":" + charged
                        + ",\"state\":\"" + jsonEscape(String.valueOf(player.level().getBlockState(dashCaBlockPos))) + "\""
                        + ",\"mainHand\":\"" + jsonEscape(String.valueOf(player.getMainHandItem())) + "\"");
                // #endregion
                if (!charged) {
                    recordDashCaActionFailure();
                    return true;
                }
                dashCaActionStep++;
                return false;
            }
            if (dashCaActionStep == 2) {
                if (!isDashCaActionStillValid(player)) {
                    recordDashCaActionFailure();
                    return true;
                }
                boolean detonated = detonateExtremeAnchor(mc, player, dashCaBlockPos);
                // #region agent log
                debugPlacementLog("H4,H5", "CrystalPvpManager.tickDashCaAction", "dashca anchor detonate step",
                    "\"block\":" + blockJson(dashCaBlockPos) + ",\"detonatedReturn\":" + detonated
                        + ",\"state\":\"" + jsonEscape(String.valueOf(player.level().getBlockState(dashCaBlockPos))) + "\""
                        + ",\"mainHand\":\"" + jsonEscape(String.valueOf(player.getMainHandItem())) + "\"");
                // #endregion
                if (!detonated) {
                    recordDashCaActionFailure();
                    return true;
                }
                dashCaActionStep++;
                return true;
            }
            return true;
        }
        return true;
    }

    private boolean dashCaStepToward(LocalPlayer player, Vec3 target) {
        Vec3 from = player.position();
        Vec3 delta = target.subtract(from);
        double distance = delta.length();
        if (distance <= Math.max(0.05, dashCaSpeed)) {
            if (!isDashRouteClear(player, from, target)) {
                resetDashCaSequence(player);
                return false;
            }
            sendExtremePosition(player, target.x, target.y, target.z);
            return true;
        }
        Vec3 step = delta.normalize().scale(dashCaSpeed);
        Vec3 next = new Vec3(from.x + step.x, from.y + step.y, from.z + step.z);
        if (!isDashRouteClear(player, from, next)) {
            resetDashCaSequence(player);
            return false;
        }
        sendExtremePosition(player, next.x, next.y, next.z);
        return false;
    }

    private boolean isDashRouteClear(LocalPlayer player, Vec3 from, Vec3 to) {
        Vec3 delta = to.subtract(from);
        double distance = delta.length();
        int steps = Math.max(1, (int) Math.ceil(distance / 0.5));
        for (int i = 1; i <= steps; i++) {
            double t = (double) i / steps;
            Vec3 sample = new Vec3(from.x + delta.x * t, from.y + delta.y * t, from.z + delta.z * t);
            if (!isDashBodyClear(player, sample)) {
                // #region agent log
                debugPlacementLog("ROLLBACK_ROUTE", "CrystalPvpManager.isDashRouteClear", "dash route blocked",
                    "\"from\":" + vecJson(from) + ",\"to\":" + vecJson(to)
                        + ",\"sample\":" + vecJson(sample) + ",\"sampleIndex\":" + i
                        + ",\"steps\":" + steps + ",\"distance\":" + distance
                        + "," + dashBodyBlockerJson(player, sample)
                        + "," + dashCaDebugState(player));
                // #endregion
                return false;
            }
        }
        return true;
    }

    private String dashBodyBlockerJson(LocalPlayer player, Vec3 position) {
        var level = player.level();
        AABB box = new AABB(
            position.x - 0.30, position.y, position.z - 0.30,
            position.x + 0.30, position.y + 1.80, position.z + 0.30
        );
        int minX = (int) Math.floor(box.minX);
        int maxX = (int) Math.floor(box.maxX);
        int minY = (int) Math.floor(box.minY);
        int maxY = (int) Math.floor(box.maxY);
        int minZ = (int) Math.floor(box.minZ);
        int maxZ = (int) Math.floor(box.maxZ);
        for (int x = minX; x <= maxX; x++) {
            for (int y = minY; y <= maxY; y++) {
                for (int z = minZ; z <= maxZ; z++) {
                    BlockPos pos = new BlockPos(x, y, z);
                    if (!level.getBlockState(pos).getCollisionShape(level, pos).isEmpty()) {
                        return "\"blockerType\":\"block\",\"blockerPos\":" + blockJson(pos)
                            + ",\"blockState\":\"" + jsonEscape(String.valueOf(level.getBlockState(pos))) + "\"";
                    }
                }
            }
        }
        List<Entity> blockers = level.getEntities(player, box, e -> e.isAlive() && e instanceof LivingEntity);
        if (!blockers.isEmpty()) {
            Entity entity = blockers.get(0);
            return "\"blockerType\":\"entity\",\"entityId\":" + entity.getId()
                + ",\"entityType\":\"" + jsonEscape(String.valueOf(entity.getType())) + "\""
                + ",\"entityBox\":\"" + jsonEscape(String.valueOf(entity.getBoundingBox())) + "\"";
        }
        return "\"blockerType\":\"unknown\"";
    }

    private boolean isDashBodyClear(LocalPlayer player, Vec3 position) {
        var level = player.level();
        AABB box = new AABB(
            position.x - 0.30, position.y, position.z - 0.30,
            position.x + 0.30, position.y + 1.80, position.z + 0.30
        );
        int minX = (int) Math.floor(box.minX);
        int maxX = (int) Math.floor(box.maxX);
        int minY = (int) Math.floor(box.minY);
        int maxY = (int) Math.floor(box.maxY);
        int minZ = (int) Math.floor(box.minZ);
        int maxZ = (int) Math.floor(box.maxZ);
        for (int x = minX; x <= maxX; x++) {
            for (int y = minY; y <= maxY; y++) {
                for (int z = minZ; z <= maxZ; z++) {
                    BlockPos pos = new BlockPos(x, y, z);
                    if (!level.getBlockState(pos).getCollisionShape(level, pos).isEmpty()) {
                        return false;
                    }
                }
            }
        }
        return level.getEntities(player, box, e -> e.isAlive() && e instanceof LivingEntity).isEmpty();
    }

    private List<Vec3> findDashPath(LocalPlayer player, Vec3 from, Vec3 to) {
        return findDashPath(player, from, to, false);
    }

    private List<Vec3> findDashPath(LocalPlayer player, Vec3 from, Vec3 to, boolean allowPartial) {
        AStarPathfinder.Options options = allowPartial
            ? AStarPathfinder.PARTIAL_OPTIONS
            : AStarPathfinder.DEFAULT_OPTIONS;
        return AStarPathfinder.findPath(player, from, to, options);
    }

    private void selectHotbarSlot(LocalPlayer player, int slot) {
        if (player == null || player.connection == null || slot < 0 || slot > 8) return;
        int before = player.getInventory().getSelectedSlot();
        ItemStack beforeItem = player.getInventory().getItem(before);
        ItemStack targetItem = player.getInventory().getItem(slot);
        if (player.getInventory().getSelectedSlot() != slot) {
            player.getInventory().setSelectedSlot(slot);
        }
        player.connection.send(new ServerboundSetCarriedItemPacket(slot));
        // #region agent log
        debugPlacementLog("ROLLBACK_SLOT", "CrystalPvpManager.selectHotbarSlot", "sent carried item slot packet",
            "\"beforeSlot\":" + before + ",\"targetSlot\":" + slot
                + ",\"beforeItem\":" + itemStackJson(beforeItem)
                + ",\"targetItem\":" + itemStackJson(targetItem)
                + "," + dashCaDebugState(player));
        // #endregion
    }

    private void restoreDashCaState(LocalPlayer player) {
        debugPlacementLog("ROLLBACK_RESET", "CrystalPvpManager.restoreDashCaState", "restoring dashca yaw pitch slot",
            "\"oldYaw\":" + dashCaOldYaw + ",\"oldPitch\":" + dashCaOldPitch
                + ",\"oldSlot\":" + dashCaOldSlot
                + "," + dashCaDebugState(player));
        player.setYRot(dashCaOldYaw);
        player.setXRot(dashCaOldPitch);
        selectHotbarSlot(player, dashCaOldSlot);
    }

    private void resetDashCaSequence(LocalPlayer player) {
        debugPlacementLog("ROLLBACK_RESET", "CrystalPvpManager.resetDashCaSequence", "resetting dashca sequence",
            "\"willRestore\":" + (player != null && dashCaPhase != 4)
                + ",\"origin\":" + vecJson(dashCaOrigin)
                + ",\"actionPos\":" + vecJson(dashCaActionPos)
                + ",\"block\":" + blockJson(dashCaBlockPos)
                + ",\"lastSent\":" + vecJson(dashCaLastSentPos)
                + ",\"lastSentTick\":" + dashCaLastSentTick
                + "," + dashCaDebugState(player));
        if (player != null && dashCaPhase != 4) {
            restoreDashCaState(player);
        }
        dashCaPhase = 0;
        dashCaOrigin = null;
        dashCaActionPos = null;
        dashCaBlockPos = null;
        dashCaPayload = null;
        dashCaTarget = null;
        dashCaPath = List.of();
        dashCaPathIndex = 0;
        dashCaPathStartTick = 0;
        dashCaActionStep = 0;
        dashCaLastSentPos = null;
        dashCaLastSentTick = -1000;
    }

    private void setDashCaPath(List<Vec3> path) {
        dashCaPath = path == null ? List.of() : path;
        dashCaPathIndex = 0;
        dashCaPathStartTick = tickCount;
    }

    private void sendExtremePosition(LocalPlayer player, double x, double y, double z) {
        Vec3 from = player.position();
        Vec3 targetPos = new Vec3(x, y, z);
        logHeadTeleportRisk(player, targetPos);
        boolean onGround = Math.abs(y - player.getY()) < 0.001;
        dashCaLastSentPos = targetPos;
        dashCaLastSentTick = tickCount;
        // #region agent log
        debugPlacementLog("ROLLBACK_MOVE", "CrystalPvpManager.sendExtremePosition", "sending dash position packet",
            "\"from\":" + vecJson(from) + ",\"to\":" + vecJson(targetPos)
                + ",\"distance\":" + from.distanceTo(targetPos)
                + ",\"onGround\":" + onGround
                + ",\"horizontalCollision\":" + player.horizontalCollision
                + "," + dashCaDebugState(player));
        // #endregion
        player.setPos(x, y, z);
        player.setOnGround(onGround);
        player.connection.send(new ServerboundMovePlayerPacket.PosRot(
            x, y, z, player.getYRot(), player.getXRot(), onGround, player.horizontalCollision));
    }

    private void sendExtremeRotation(LocalPlayer player) {
        boolean onGround = player.onGround();
        // #region agent log
        debugPlacementLog("ROLLBACK_MOVE", "CrystalPvpManager.sendExtremeRotation", "sending dash rotation packet",
            "\"pos\":" + vecJson(player.position()) + ",\"yaw\":" + player.getYRot()
                + ",\"pitch\":" + player.getXRot() + ",\"onGround\":" + onGround
                + "," + dashCaDebugState(player));
        // #endregion
        player.connection.send(new ServerboundMovePlayerPacket.PosRot(
            player.getX(), player.getY(), player.getZ(), player.getYRot(), player.getXRot(), onGround, player.horizontalCollision));
    }

    private void logHeadTeleportRisk(LocalPlayer player, Vec3 targetPos) {
        if (tickCount - lastHeadRiskLogTick < 5) return;
        AABB standBox = new AABB(
            targetPos.x - 0.30, targetPos.y, targetPos.z - 0.30,
            targetPos.x + 0.30, targetPos.y + 1.80, targetPos.z + 0.30
        );
        List<Entity> nearby = player.level().getEntities(player, standBox.inflate(1.2, 1.2, 1.2),
            e -> e.isAlive() && e instanceof LivingEntity);
        for (Entity entity : nearby) {
            AABB bb = entity.getBoundingBox();
            boolean horizontalOverlap = standBox.maxX > bb.minX && standBox.minX < bb.maxX
                && standBox.maxZ > bb.minZ && standBox.minZ < bb.maxZ;
            boolean headBand = targetPos.y >= bb.maxY - 0.25 && targetPos.y <= bb.maxY + 1.25;
            boolean bodyIntersect = standBox.intersects(bb);
            if (horizontalOverlap && (headBand || bodyIntersect)) {
                lastHeadRiskLogTick = tickCount;
                // #region agent log
                debugPlacementLog("HEAD1,HEAD2,HEAD3", "CrystalPvpManager.sendExtremePosition", "head teleport risk",
                    "\"targetPos\":" + vecJson(targetPos)
                        + ",\"entityId\":" + entity.getId()
                        + ",\"entityType\":\"" + jsonEscape(String.valueOf(entity.getType())) + "\""
                        + ",\"entityBox\":\"" + jsonEscape(String.valueOf(bb)) + "\""
                        + ",\"horizontalOverlap\":" + horizontalOverlap
                        + ",\"headBand\":" + headBand
                        + ",\"bodyIntersect\":" + bodyIntersect
                        + ",\"dashPhase\":" + dashCaPhase
                        + ",\"payload\":\"" + (dashCaPayload == null ? "" : dashCaPayload.name()) + "\"");
                // #endregion
                return;
            }
        }
    }

    private Vec3 crystalInteractionPoint(BlockPos base) {
        return new Vec3(base.getX() + 0.5, base.getY() + 1.0, base.getZ() + 0.5);
    }

    private Vec3 findExtremeStandPos(LocalPlayer player, LivingEntity target, Vec3 interactionPoint) {
        List<StandCandidate> candidates = findExtremeStandCandidates(player, target, interactionPoint);
        return candidates.isEmpty() ? null : candidates.get(0).position();
    }

    private DashCaRoute findReachableDashCaRoute(LocalPlayer player, LivingEntity target, Vec3 interactionPoint) {
        List<StandCandidate> candidates = findExtremeStandCandidates(player, target, interactionPoint);
        int checked = 0;
        for (StandCandidate candidate : candidates) {
            if (checked++ >= DASH_CA_CRYSTAL_ROUTE_CHECKS) break;
            if (isDashCaStandTemporarilyBlocked(candidate.position())) continue;
            List<Vec3> path = findDashPath(player, player.position(), candidate.position());
            if (!path.isEmpty()) {
                Vec3 actionPos = path.get(path.size() - 1);
                double reach = eyeAt(actionPos).distanceTo(interactionPoint);
                if (reach < 1.5 || reach > DASH_CA_PLAN_REACH) continue;
                return new DashCaRoute(actionPos, path);
            }
        }
        // #region agent log
        debugPlacementLog("H3", "CrystalPvpManager.findReachableDashCaRoute", "all stand candidates were unreachable",
            "\"candidateCount\":" + candidates.size() + ",\"checked\":" + checked
                + ",\"from\":" + vecJson(player.position()) + ",\"interaction\":" + vecJson(interactionPoint));
        // #endregion
        return null;
    }

    private boolean followDashCaApproachPath(LocalPlayer player, LivingEntity target) {
        if (target == null || !target.isAlive()) return false;
        List<Vec3> approach = findDashCaApproachPath(player, target);
        if (approach.isEmpty()) {
            extremeTickCounter = 4;
            // #region agent log
            debugPlacementLog("H3,H5", "CrystalPvpManager.followDashCaApproachPath", "dashca no partial approach path",
                "\"from\":" + vecJson(player.position()) + ",\"target\":" + entityJson(target));
            // #endregion
            return false;
        }
        dashCaTarget = target;
        setDashCaPath(approach);
        dashCaPhase = 4;
        // #region agent log
        debugPlacementLog("H3,H5", "CrystalPvpManager.followDashCaApproachPath", "dashca following partial approach path",
            "\"from\":" + vecJson(player.position()) + ",\"next\":" + vecJson(approach.get(0))
                + ",\"pathSize\":" + approach.size() + ",\"target\":" + entityJson(target));
        // #endregion
        return dashCaFollowPath(player);
    }

    private boolean followDashCaEnclosedApproachPath(LocalPlayer player, LivingEntity target) {
        List<Vec3> approach = findDashCaEnclosedApproachPath(player, target);
        if (approach.isEmpty()) {
            extremeTickCounter = 4;
            return false;
        }
        dashCaTarget = target;
        setDashCaPath(approach);
        dashCaPhase = 4;
        return dashCaFollowPath(player);
    }

    private List<Vec3> findDashCaEnclosedApproachPath(LocalPlayer player, LivingEntity target) {
        Vec3 targetPos = target.position();
        Vec3 current = player.position();
        List<StandCandidate> candidates = new ArrayList<>();
        double phase = ((tickCount + extremeOffsetIndex++) % 16) * Math.PI / 8.0;
        for (int radiusStep = 0; radiusStep < 4; radiusStep++) {
            double radius = 2.15 + radiusStep * 0.22;
            for (int i = 0; i < 16; i++) {
                double angle = phase + i * Math.PI / 8.0;
                Vec3 candidate = new Vec3(
                    targetPos.x + Math.cos(angle) * radius,
                    targetPos.y,
                    targetPos.z + Math.sin(angle) * radius
                );
                if (!isDashBodyClear(player, candidate)) continue;
                double distance = candidate.distanceTo(targetPos);
                if (distance > MELEE_RANGE || distance < 1.2) continue;
                double score = -Math.abs(2.35 - distance) - current.distanceTo(candidate) * 0.05 + Math.random() * 0.2;
                candidates.add(new StandCandidate(candidate, score));
            }
        }
        candidates.sort(Comparator.comparingDouble(StandCandidate::score).reversed());
        int checked = 0;
        for (StandCandidate candidate : candidates) {
            if (checked++ >= 8) break;
            if (isDashCaStandTemporarilyBlocked(candidate.position())) continue;
            List<Vec3> path = findDashPath(player, current, candidate.position(), true);
            if (!path.isEmpty()) return path;
        }
        return List.of();
    }

    private List<Vec3> findDashCaApproachPath(LocalPlayer player, LivingEntity target) {
        if (dashCaScramble) {
            List<Vec3> orbit = findDashCaScrambleOrbitPath(player, target);
            if (!orbit.isEmpty()) return orbit;
        }
        List<Vec3> chase = findDashCaFarChasePath(player, target);
        if (!chase.isEmpty()) return chase;

        List<StandCandidate> candidates = findExtremeStandCandidates(player, target, target.position());
        int checked = 0;
        for (StandCandidate candidate : candidates) {
            if (checked++ >= DASH_CA_APPROACH_ROUTE_CHECKS) break;
            if (isDashCaStandTemporarilyBlocked(candidate.position())) continue;
            List<Vec3> path = findDashPath(player, player.position(), candidate.position(), true);
            if (!path.isEmpty()) return path;
        }
        return List.of();
    }

    private List<Vec3> findDashCaScrambleOrbitPath(LocalPlayer player, LivingEntity target) {
        List<StandCandidate> candidates = findExtremeStandCandidates(player, target, target.position());
        int checked = 0;
        for (StandCandidate candidate : candidates) {
            if (checked++ >= 16) break;
            if (isDashCaStandTemporarilyBlocked(candidate.position())) continue;
            List<Vec3> path = findDashPath(player, player.position(), candidate.position(), true);
            if (!path.isEmpty()) return path;
        }
        return List.of();
    }

    private List<Vec3> findDashCaFarChasePath(LocalPlayer player, LivingEntity target) {
        Vec3 from = player.position();
        Vec3 to = target.position();
        double dx = to.x - from.x;
        double dz = to.z - from.z;
        double horizontal = Math.sqrt(dx * dx + dz * dz);
        if (horizontal <= 14.0) return List.of();

        double step = Math.min(10.0, horizontal - 9.0);
        Vec3 goal = new Vec3(
            from.x + dx / horizontal * step,
            from.y,
            from.z + dz / horizontal * step
        );
        return findDashPath(player, from, goal, true);
    }

    private DashCaPlan findReachableAnchorPlan(LocalPlayer player, LivingEntity target) {
        List<AnchorCandidate> anchors = findExtremeAnchorCandidates(player, target);
        int anchorChecked = 0;
        int standChecked = 0;
        for (AnchorCandidate anchor : anchors) {
            if (anchorChecked++ >= DASH_CA_ANCHOR_CHECKS) break;
            Vec3 interactionPoint = Vec3.atCenterOf(anchor.pos());
            List<StandCandidate> stands = findExtremeStandCandidates(player, target, interactionPoint);
            for (StandCandidate stand : stands) {
                if (standChecked++ >= DASH_CA_ANCHOR_STAND_CHECKS) break;
                if (isDashCaStandTemporarilyBlocked(stand.position())) continue;
                double planSelfDamage = estimateAnchorSelfDamage(stand.position().distanceTo(interactionPoint), true);
                if (planSelfDamage > maxSelfDamage || (antiSuicide && planSelfDamage >= player.getHealth() + player.getAbsorptionAmount())) {
                    continue;
                }
                List<Vec3> path = findDashPath(player, player.position(), stand.position());
                if (!path.isEmpty()) {
                    Vec3 actionPos = path.get(path.size() - 1);
                    double reach = eyeAt(actionPos).distanceTo(interactionPoint);
                    if (reach < 1.5 || reach > DASH_CA_PLAN_REACH) continue;
                    double actionSelfDamage = estimateAnchorSelfDamage(actionPos.distanceTo(interactionPoint), true);
                    if (actionSelfDamage > maxSelfDamage || (antiSuicide && actionSelfDamage >= player.getHealth() + player.getAbsorptionAmount())) {
                        continue;
                    }
                    // #region agent log
                    debugPlacementLog("H3,H5", "CrystalPvpManager.findReachableAnchorPlan", "reachable anchor plan selected",
                        "\"anchor\":" + blockJson(anchor.pos()) + ",\"actionPos\":" + vecJson(actionPos)
                            + ",\"pathSize\":" + path.size() + ",\"anchorChecked\":" + anchorChecked
                            + ",\"standChecked\":" + standChecked
                            + ",\"planSelfDamage\":" + actionSelfDamage
                            + ",\"maxSelfDamage\":" + maxSelfDamage);
                    // #endregion
                    return new DashCaPlan(anchor.pos(), actionPos, path);
                }
            }
        }
        // #region agent log
        debugPlacementLog("H3,H5", "CrystalPvpManager.findReachableAnchorPlan", "no reachable anchor plan",
            "\"anchorCount\":" + anchors.size() + ",\"anchorChecked\":" + anchorChecked
                + ",\"standChecked\":" + standChecked + ",\"from\":" + vecJson(player.position())
                + ",\"maxSelfDamage\":" + maxSelfDamage
                + ",\"health\":" + (player.getHealth() + player.getAbsorptionAmount())
                + ",\"target\":" + entityJson(target));
        // #endregion
        return null;
    }

    private boolean isDashCaStandTemporarilyBlocked(Vec3 position) {
        BlockPos block = BlockPos.containing(position);
        Integer until = failedDashCaStandUntilTicks.get(block);
        if (until == null) return false;
        if (tickCount <= until) {
            debugPlacementLog("ROLLBACK_BLOCKLIST", "CrystalPvpManager.isDashCaStandTemporarilyBlocked", "dashca stand temporarily blocked",
                "\"position\":" + vecJson(position) + ",\"block\":" + blockJson(block)
                    + ",\"until\":" + until + ",\"remaining\":" + (until - tickCount));
            return true;
        }
        failedDashCaStandUntilTicks.remove(block);
        return false;
    }

    private void recordDashCaStandFailure(Vec3 position) {
        int until = tickCount + 80;
        failedDashCaStandUntilTicks.put(BlockPos.containing(position), until);
        debugPlacementLog("ROLLBACK_BLOCKLIST", "CrystalPvpManager.recordDashCaStandFailure", "recorded dashca stand failure",
            "\"position\":" + vecJson(position) + ",\"block\":" + blockJson(BlockPos.containing(position))
                + ",\"until\":" + until);
    }

    private boolean isDashCaActionTemporarilyBlocked(BlockPos pos) {
        Integer until = failedDashCaActionUntilTicks.get(pos);
        if (until == null) return false;
        if (tickCount <= until) {
            debugPlacementLog("ROLLBACK_BLOCKLIST", "CrystalPvpManager.isDashCaActionTemporarilyBlocked", "dashca action block temporarily blocked",
                "\"block\":" + blockJson(pos) + ",\"until\":" + until
                    + ",\"remaining\":" + (until - tickCount));
            return true;
        }
        failedDashCaActionUntilTicks.remove(pos);
        return false;
    }

    private void recordDashCaActionFailure() {
        debugPlacementLog("ROLLBACK_BLOCKLIST", "CrystalPvpManager.recordDashCaActionFailure", "recording dashca action failure",
            "\"block\":" + blockJson(dashCaBlockPos)
                + ",\"actionPos\":" + vecJson(dashCaActionPos)
                + ",\"until\":" + (tickCount + 80)
                + ",\"payload\":\"" + (dashCaPayload == null ? "" : dashCaPayload.name()) + "\"");
        if (dashCaBlockPos != null) {
            failedDashCaActionUntilTicks.put(dashCaBlockPos, tickCount + 80);
            if (dashCaPayload == DashCaPayload.ANCHOR) {
                recordExtremeAnchorFailure(dashCaBlockPos);
            }
        }
        if (dashCaActionPos != null) {
            recordDashCaStandFailure(dashCaActionPos);
        }
    }

    private boolean isDashCaClose(LocalPlayer player, LivingEntity target) {
        if (player == null || target == null) return false;
        return player.position().distanceTo(target.position()) <= 9.0;
    }

    private List<StandCandidate> findExtremeStandCandidates(LocalPlayer player, LivingEntity target, Vec3 interactionPoint) {
        Vec3 targetPos = target.position();
        Vec3 current = player.position();
        List<StandCandidate> candidates = new ArrayList<>();
        double phase = dashCaScramble ? ((tickCount + extremeOffsetIndex++) % 16) * Math.PI / 8.0 : 0.0;
        for (int radiusStep = 0; radiusStep < 4; radiusStep++) {
            double radius = dashCaScramble ? 3.75 + radiusStep * 0.18 : 3.2 + radiusStep * 0.35;
            for (int i = 0; i < 16; i++) {
                double angle = phase + i * Math.PI / 8.0;
                Vec3 candidate = new Vec3(
                    interactionPoint.x + Math.cos(angle) * radius,
                    targetPos.y,
                    interactionPoint.z + Math.sin(angle) * radius
                );
                if (!isExtremeStandSafe(player, candidate)) continue;
                double reach = eyeAt(candidate).distanceTo(interactionPoint);
                if (reach < 1.5 || reach > DASH_CA_PLAN_REACH) continue;
                double targetGap = candidate.distanceTo(targetPos);
                if (targetGap < 2.4) continue;
                double returnPenalty = current.distanceTo(candidate) * 0.03;
                double preferredReach = dashCaScramble ? 3.95 : 3.4;
                double score;
                if (dashCaScramble) {
                    double moveDistance = current.distanceTo(candidate);
                    double jumpBonus = moveDistance >= DASH_CA_SCRAMBLE_MIN_JUMP_DISTANCE
                        ? 120.0
                        : moveDistance * 8.0;
                    score = jumpBonus
                        + Math.random() * 30.0
                        - Math.abs(preferredReach - reach) * 4.0
                        - returnPenalty;
                } else {
                    score = targetGap - Math.abs(preferredReach - reach) * 2.0 - returnPenalty;
                }
                candidates.add(new StandCandidate(candidate, score));
            }
        }
        candidates.sort(Comparator.comparingDouble(StandCandidate::score).reversed());
        return candidates;
    }

    private Vec3 eyeAt(Vec3 feet) {
        return new Vec3(feet.x, feet.y + 1.62, feet.z);
    }

    private boolean isExtremeStandSafe(LocalPlayer player, Vec3 candidate) {
        return isDashBodyClear(player, candidate);
    }

    private void lookAtEntity(LocalPlayer player, LivingEntity target) {
        Vec3 eye = player.getEyePosition(1.0f);
        Vec3 targetEye = target.getEyePosition(1.0f);
        double dx = targetEye.x - eye.x;
        double dy = targetEye.y - eye.y;
        double dz = targetEye.z - eye.z;
        double horizontal = Math.sqrt(dx * dx + dz * dz);
        player.setYRot((float) Math.toDegrees(Math.atan2(-dx, dz)));
        player.setXRot((float) -Math.toDegrees(Math.atan2(dy, horizontal)));
    }

    private boolean placeExtremeCrystal(Minecraft mc, LocalPlayer player, BlockPos base) {
        if (!canPlaceCrystal(base, player)) {
            debugPlacementLog("ROLLBACK_ACTION", "CrystalPvpManager.placeExtremeCrystal", "crystal place failed canPlace false",
                "\"block\":" + blockJson(base)
                    + ",\"state\":\"" + jsonEscape(String.valueOf(player.level().getBlockState(base))) + "\""
                    + ",\"aboveState\":\"" + jsonEscape(String.valueOf(player.level().getBlockState(base.above()))) + "\""
                    + ",\"above2State\":\"" + jsonEscape(String.valueOf(player.level().getBlockState(base.above(2)))) + "\""
                    + "," + dashCaDebugState(player));
            return false;
        }
        InteractionHand hand = getCrystalHand(player);
        if (hand == null) {
            debugPlacementLog("ROLLBACK_ACTION", "CrystalPvpManager.placeExtremeCrystal", "crystal place failed missing hand",
                "\"block\":" + blockJson(base) + "," + dashCaDebugState(player));
            return false;
        }
        if (hand == InteractionHand.MAIN_HAND) {
            int crystalSlot = findCrystalSlot(player);
            if (crystalSlot == -1) {
                debugPlacementLog("ROLLBACK_ACTION", "CrystalPvpManager.placeExtremeCrystal", "crystal place failed missing hotbar crystal",
                    "\"block\":" + blockJson(base) + "," + dashCaDebugState(player));
                return false;
            }
            selectHotbarSlot(player, crystalSlot);
        }
        BlockHitResult hit = crystalHitResult(base);
        if (!canReachHit(player, hit)) {
            debugPlacementLog("ROLLBACK_ACTION", "CrystalPvpManager.placeExtremeCrystal", "crystal place failed reach",
                "\"block\":" + blockJson(base) + ",\"hit\":" + hitJson(hit)
                    + ",\"eye\":" + vecJson(player.getEyePosition(1.0f))
                    + ",\"reach\":" + player.getEyePosition(1.0f).distanceTo(hit.getLocation())
                    + "," + dashCaDebugState(player));
            return false;
        }
        debugPlacementLog("ROLLBACK_ACTION", "CrystalPvpManager.placeExtremeCrystal", "sending useItemOn for crystal",
            "\"block\":" + blockJson(base) + ",\"hand\":\"" + hand.name() + "\""
                + ",\"hit\":" + hitJson(hit)
                + ",\"reach\":" + player.getEyePosition(1.0f).distanceTo(hit.getLocation())
                + "," + dashCaDebugState(player));
        mc.gameMode.useItemOn(player, hand, hit);
        player.swing(hand);
        return true;
    }

    private BlockHitResult crystalHitResult(BlockPos base) {
        Vec3 hitVec = new Vec3(base.getX() + 0.5, base.getY() + 1.0, base.getZ() + 0.5);
        return new BlockHitResult(hitVec, Direction.UP, base, false);
    }

    private void breakExtremeCrystalNearBase(Minecraft mc, LocalPlayer player, BlockPos base) {
        Vec3 expected = new Vec3(base.getX() + 0.5, base.getY() + 1.0, base.getZ() + 0.5);
        AABB searchBox = new AABB(expected, expected).inflate(2.2);
        EndCrystal best = null;
        double bestDist = Double.MAX_VALUE;
        for (EndCrystal crystal : player.level().getEntitiesOfClass(EndCrystal.class, searchBox, Entity::isAlive)) {
            double dist = crystal.position().distanceToSqr(expected);
            if (dist < bestDist) {
                bestDist = dist;
                best = crystal;
            }
        }
        if (best != null) {
            debugPlacementLog("ROLLBACK_ACTION", "CrystalPvpManager.breakExtremeCrystalNearBase", "attacking nearby crystal",
                "\"base\":" + blockJson(base) + ",\"crystalId\":" + best.getId()
                    + ",\"crystalPos\":" + vecJson(best.position())
                    + ",\"distance\":" + player.distanceTo(best)
                    + "," + dashCaDebugState(player));
            mc.gameMode.attack(player, best);
            player.swing(InteractionHand.MAIN_HAND);
        } else {
            debugPlacementLog("ROLLBACK_ACTION", "CrystalPvpManager.breakExtremeCrystalNearBase", "no nearby crystal to break",
                "\"base\":" + blockJson(base) + ",\"expected\":" + vecJson(expected)
                    + "," + dashCaDebugState(player));
        }
    }

    private boolean placeChargeAndDetonateAnchor(Minecraft mc, LocalPlayer player, BlockPos anchorPos) {
        if (!placeExtremeAnchorBlock(mc, player, anchorPos)) return false;
        if (!chargeExtremeAnchor(mc, player, anchorPos)) return false;
        return detonateExtremeAnchor(mc, player, anchorPos);
    }

    private boolean placeExtremeAnchorBlock(Minecraft mc, LocalPlayer player, BlockPos anchorPos) {
        int anchorSlot = findAnchorSlot(player);
        if (anchorSlot == -1) return false;
        boolean placed = placeBlockAt(mc, player, anchorPos, anchorSlot);
        if (placed) {
            recordExtremeAnchorSuccess(anchorPos);
        } else {
            recordExtremeAnchorFailure(anchorPos);
        }
        return placed;
    }

    private boolean chargeExtremeAnchor(Minecraft mc, LocalPlayer player, BlockPos anchorPos) {
        int glowstoneSlot = findGlowstoneSlot(player);
        if (glowstoneSlot == -1) {
            debugPlacementLog("ROLLBACK_ACTION", "CrystalPvpManager.chargeExtremeAnchor", "anchor charge failed missing glowstone",
                "\"block\":" + blockJson(anchorPos) + "," + dashCaDebugState(player));
            return false;
        }
        if (!player.level().getBlockState(anchorPos).is(Blocks.RESPAWN_ANCHOR)) {
            debugPlacementLog("ROLLBACK_ACTION", "CrystalPvpManager.chargeExtremeAnchor", "anchor charge failed missing anchor block",
                "\"block\":" + blockJson(anchorPos)
                    + ",\"state\":\"" + jsonEscape(String.valueOf(player.level().getBlockState(anchorPos))) + "\""
                    + "," + dashCaDebugState(player));
            return false;
        }

        BlockHitResult hit = anchorHitResult(player, anchorPos);
        if (!canReachHit(player, hit)) {
            debugPlacementLog("ROLLBACK_ACTION", "CrystalPvpManager.chargeExtremeAnchor", "anchor charge failed reach",
                "\"block\":" + blockJson(anchorPos) + ",\"hit\":" + hitJson(hit)
                    + ",\"eye\":" + vecJson(player.getEyePosition(1.0f))
                    + ",\"reach\":" + player.getEyePosition(1.0f).distanceTo(hit.getLocation())
                    + "," + dashCaDebugState(player));
            return false;
        }

        selectHotbarSlot(player, glowstoneSlot);
        if (!player.getMainHandItem().is(Items.GLOWSTONE)) {
            debugPlacementLog("ROLLBACK_ACTION", "CrystalPvpManager.chargeExtremeAnchor", "anchor charge failed main hand not glowstone",
                "\"block\":" + blockJson(anchorPos) + ",\"glowstoneSlot\":" + glowstoneSlot
                    + "," + dashCaDebugState(player));
            return false;
        }
        debugPlacementLog("ROLLBACK_ACTION", "CrystalPvpManager.chargeExtremeAnchor", "sending useItemOn for anchor charge",
            "\"block\":" + blockJson(anchorPos) + ",\"hit\":" + hitJson(hit)
                + ",\"reach\":" + player.getEyePosition(1.0f).distanceTo(hit.getLocation())
                + "," + dashCaDebugState(player));
        mc.gameMode.useItemOn(player, InteractionHand.MAIN_HAND, hit);
        player.swing(InteractionHand.MAIN_HAND);
        return true;
    }

    private boolean detonateExtremeAnchor(Minecraft mc, LocalPlayer player, BlockPos anchorPos) {
        if (!player.level().getBlockState(anchorPos).is(Blocks.RESPAWN_ANCHOR)) {
            debugPlacementLog("ROLLBACK_ACTION", "CrystalPvpManager.detonateExtremeAnchor", "anchor detonate failed missing anchor block",
                "\"block\":" + blockJson(anchorPos)
                    + ",\"state\":\"" + jsonEscape(String.valueOf(player.level().getBlockState(anchorPos))) + "\""
                    + "," + dashCaDebugState(player));
            return false;
        }
        BlockHitResult hit = anchorHitResult(player, anchorPos);
        if (!canReachHit(player, hit)) {
            debugPlacementLog("ROLLBACK_ACTION", "CrystalPvpManager.detonateExtremeAnchor", "anchor detonate failed reach",
                "\"block\":" + blockJson(anchorPos) + ",\"hit\":" + hitJson(hit)
                    + ",\"eye\":" + vecJson(player.getEyePosition(1.0f))
                    + ",\"reach\":" + player.getEyePosition(1.0f).distanceTo(hit.getLocation())
                    + "," + dashCaDebugState(player));
            return false;
        }
        int detonatorSlot = findAnchorDetonatorSlot(player);
        if (detonatorSlot == -1) {
            debugPlacementLog("ROLLBACK_ACTION", "CrystalPvpManager.detonateExtremeAnchor", "anchor detonate failed missing detonator slot",
                "\"block\":" + blockJson(anchorPos) + "," + dashCaDebugState(player));
            return false;
        }
        selectHotbarSlot(player, detonatorSlot);
        if (player.getMainHandItem().is(Items.GLOWSTONE)) {
            debugPlacementLog("ROLLBACK_ACTION", "CrystalPvpManager.detonateExtremeAnchor", "anchor detonate failed main hand still glowstone",
                "\"block\":" + blockJson(anchorPos) + ",\"detonatorSlot\":" + detonatorSlot
                    + "," + dashCaDebugState(player));
            return false;
        }
        debugPlacementLog("ROLLBACK_ACTION", "CrystalPvpManager.detonateExtremeAnchor", "sending useItemOn for anchor detonate",
            "\"block\":" + blockJson(anchorPos) + ",\"hit\":" + hitJson(hit)
                + ",\"reach\":" + player.getEyePosition(1.0f).distanceTo(hit.getLocation())
                + "," + dashCaDebugState(player));
        mc.gameMode.useItemOn(player, InteractionHand.MAIN_HAND, hit);
        player.swing(InteractionHand.MAIN_HAND);
        return true;
    }

    private BlockHitResult anchorHitResult(LocalPlayer player, BlockPos anchorPos) {
        Vec3 center = Vec3.atCenterOf(anchorPos);
        Vec3 eye = player.getEyePosition(1.0f);
        double dx = eye.x - center.x;
        double dy = eye.y - center.y;
        double dz = eye.z - center.z;
        Direction face;
        if (Math.abs(dy) > Math.abs(dx) && Math.abs(dy) > Math.abs(dz)) {
            face = dy > 0.0 ? Direction.UP : Direction.DOWN;
        } else if (Math.abs(dx) > Math.abs(dz)) {
            face = dx > 0.0 ? Direction.EAST : Direction.WEST;
        } else {
            face = dz > 0.0 ? Direction.SOUTH : Direction.NORTH;
        }
        Vec3 hitVec = center.add(face.getStepX() * 0.5, face.getStepY() * 0.5, face.getStepZ() * 0.5);
        return new BlockHitResult(hitVec, face, anchorPos, false);
    }

    private int findAnchorDetonatorSlot(LocalPlayer player) {
        int swordSlot = findSwordSlot(player, false);
        if (swordSlot != -1) return swordSlot;
        int fallbackSlot = -1;
        for (int i = 0; i < 9; i++) {
            ItemStack stack = player.getInventory().getItem(i);
            if (stack.isEmpty()) return i;
            if (!stack.is(Items.GLOWSTONE)) {
                if (fallbackSlot == -1) fallbackSlot = i;
            }
            if (!stack.is(Items.GLOWSTONE) && !stack.is(Items.RESPAWN_ANCHOR) && !stack.is(Items.END_CRYSTAL) && !stack.is(Items.OBSIDIAN)) {
                return i;
            }
        }
        return fallbackSlot;
    }

    private LivingEntity findTarget(LocalPlayer player) {
        AABB searchBox = player.getBoundingBox().inflate(targetRange);
        List<LivingEntity> entities = player.level().getEntitiesOfClass(LivingEntity.class, searchBox,
            e -> e != player && e.isAlive() && !e.isSpectator());

        return entities.stream()
            .filter(e -> aggressive || e instanceof Player)
            .min(Comparator.comparingDouble(e -> e.distanceToSqr(player)))
            .orElseGet(() -> aggressive
                ? entities.stream().min(Comparator.comparingDouble(e -> e.distanceToSqr(player))).orElse(null)
                : null);
    }

    private EndCrystal findBestCrystalToBreak(LocalPlayer player, LivingEntity target) {
        List<EndCrystal> crystals = cachedCrystals;
        if (crystals == null) {
            AABB searchBox = player.getBoundingBox().inflate(breakRange + 2);
            crystals = player.level().getEntitiesOfClass(EndCrystal.class, searchBox, Entity::isAlive);
        }

        EndCrystal best = null;
        double bestScore = Double.NEGATIVE_INFINITY;

        for (EndCrystal crystal : crystals) {
            if (player.distanceTo(crystal) > breakRange) continue;

            Vec3 crystalPos = crystal.position();
            double selfDamage = calculateDamage(crystalPos, player);

            if (antiSuicide && selfDamage >= player.getHealth() + player.getAbsorptionAmount()) continue;
            if (selfDamage > maxSelfDamage) continue;

            if (target != null) {
                double targetDamage = calculateDamage(crystalPos, target);
                double effectiveMinDmg = (facePlace && target.getHealth() <= facePlaceHealth)
                    ? 1.5 : minDamage;

                if (targetDamage < effectiveMinDmg) continue;

                double score = targetDamage - selfDamage * 0.5;
                if (score > bestScore) {
                    bestScore = score;
                    best = crystal;
                }
            }
        }

        return best;
    }

    /**
     * Find best crystal placement position with angle-aware scoring.
     * Prefers bases between the player and target for optimal damage/shielding geometry.
     */
    private BlockPos findBestPlacePosition(LocalPlayer player, LivingEntity target) {
        BlockPos playerPos = player.blockPosition();
        int range = (int) Math.ceil(placeRange);
        double placeRangeSq = placeRange * placeRange;
        Vec3 playerVec = player.position();
        Vec3 targetVec = target.position();

        BlockPos best = null;
        double bestScore = Double.NEGATIVE_INFINITY;

        for (int x = -range; x <= range; x++) {
            for (int z = -range; z <= range; z++) {
                if (x * x + z * z > (range + 1) * (range + 1)) continue;
                for (int y = -5; y <= 5; y++) {
                    BlockPos pos = playerPos.offset(x, y, z);

                    if (!canPlaceCrystal(pos, player)) continue;

                    Vec3 explosionPos = new Vec3(pos.getX() + 0.5, pos.getY() + 1.0, pos.getZ() + 0.5);
                    if (playerVec.distanceToSqr(explosionPos) > placeRangeSq) continue;

                    double targetDamage = calculateDamage(explosionPos, target);

                    double selfDist = playerVec.distanceTo(explosionPos);
                    boolean shielded = playerPos.getY() == pos.getY();
                    double selfDamage = estimateSelfDamage(selfDist, shielded);

                    if (antiSuicide && selfDamage >= player.getHealth() + player.getAbsorptionAmount()) continue;
                    if (selfDamage > maxSelfDamage) continue;

                    double effectiveMinDmg = (facePlace && target.getHealth() <= facePlaceHealth)
                        ? 1.5 : minDamage;

                    if (targetDamage < effectiveMinDmg) continue;

                    double yLevelBonus = (playerPos.getY() == pos.getY()) ? 3.0 : 0.0;
                    double belowTargetBonus = (pos.getY() < target.blockPosition().getY()) ? 2.0 : 0.0;

                    // Angle bonus: prefer bases that sit between the player and target
                    // base→player vs base→target: dot=-1 means opposite sides (crystal between them)
                    Vec3 baseCenter = new Vec3(pos.getX() + 0.5, pos.getY() + 0.5, pos.getZ() + 0.5);
                    double bpX = playerVec.x - baseCenter.x;
                    double bpZ = playerVec.z - baseCenter.z;
                    double btX = targetVec.x - baseCenter.x;
                    double btZ = targetVec.z - baseCenter.z;
                    double bpLen = Math.sqrt(bpX * bpX + bpZ * bpZ);
                    double btLen = Math.sqrt(btX * btX + btZ * btZ);
                    double angleBonus = 0;
                    if (bpLen > 0.1 && btLen > 0.1) {
                        double dot = (bpX * btX + bpZ * btZ) / (bpLen * btLen);
                        // opposite sides = +6, perpendicular = +3, same side = 0
                        angleBonus = (1.0 - dot) * 3.0;
                    }

                    double clearance = blockEntityClearance(pos.above(), player, target);
                    double clearanceBonus = Math.min(clearance, 2.0) * 1.5;

                    double noKBPlaceBonus = 0;
                    if (isEffectiveNoKB()) {
                        int targetY = target.blockPosition().getY();
                        if (pos.getY() <= targetY && pos.getY() >= targetY - 1) {
                            noKBPlaceBonus = 6.0;
                        }
                    }

                    double bedrockCycleBonus = 0;
                    if (onBedrockFloor) {
                        Vec3 toTarget = targetVec.subtract(playerVec).normalize();
                        Vec3 toBase = baseCenter.subtract(playerVec).normalize();
                        double forwardDot = toTarget.x * toBase.x + toTarget.z * toBase.z;
                        if (forwardDot > 0.3) {
                            bedrockCycleBonus = 8.0 + forwardDot * 4.0;
                        }
                    }

                    double score = targetDamage - selfDamage * 0.5 + yLevelBonus + belowTargetBonus
                        + angleBonus + clearanceBonus + noKBPlaceBonus + bedrockCycleBonus;
                    if (score > bestScore) {
                        bestScore = score;
                        best = pos;
                    }
                }
            }
        }

        return best;
    }

    private boolean canPlaceCrystal(BlockPos pos, LocalPlayer player) {
        var level = player.level();

        var state = level.getBlockState(pos);
        if (!state.is(Blocks.OBSIDIAN) && !state.is(Blocks.BEDROCK)) return false;

        BlockPos above1 = pos.above();
        BlockPos above2 = pos.above(2);
        if (!level.getBlockState(above1).getCollisionShape(level, above1).isEmpty()) return false;
        if (!level.getBlockState(above2).getCollisionShape(level, above2).isEmpty()) return false;

        AABB crystalBB = new AABB(
            pos.getX() - 0.5, pos.getY() + 1, pos.getZ() - 0.5,
            pos.getX() + 1.5, pos.getY() + 3, pos.getZ() + 1.5
        );

        return level.getEntities((Entity) null, crystalBB, Entity::isAlive).isEmpty();
    }

    public static double calculateDamage(Vec3 explosionPos, LivingEntity target) {
        double distance = target.position().distanceTo(explosionPos);
        double radius = 12.0;
        if (distance >= radius) return 0;

        float exposure = ServerExplosion.getSeenPercent(explosionPos, target);
        if (exposure <= 0) return 0;

        double impact = (1.0 - distance / radius) * exposure;
        double rawDamage = (impact * impact + impact) / 2.0 * 7.0 * radius + 1;

        float armor = target.getArmorValue();
        float toughness = 0;
        var toughnessAttr = target.getAttribute(Attributes.ARMOR_TOUGHNESS);
        if (toughnessAttr != null) {
            toughness = (float) toughnessAttr.getValue();
        }
        rawDamage = getDamageAfterArmor((float) rawDamage, armor, toughness);

        return Math.max(0, rawDamage);
    }

    private static double getDamageAfterArmor(float damage, float armor, float toughness) {
        float f = 2.0F + toughness / 4.0F;
        float g = Math.max(armor * 0.2F, Math.min(20.0F, armor - damage / f));
        return damage * (1.0F - g / 25.0F);
    }

    private InteractionHand getCrystalHand(LocalPlayer player) {
        if (player.getOffhandItem().is(Items.END_CRYSTAL)) {
            return InteractionHand.OFF_HAND;
        }
        if (findCrystalSlot(player) != -1) {
            return InteractionHand.MAIN_HAND;
        }
        return null;
    }

    private int findCrystalSlot(LocalPlayer player) {
        for (int i = 0; i < 9; i++) {
            if (player.getInventory().getItem(i).is(Items.END_CRYSTAL)) {
                return i;
            }
        }
        return -1;
    }

    // --- Getters/Setters ---

    public boolean isEnabled() { return enabled; }
    public void toggleEnabled() {
        enabled = !enabled;
        placeTickCounter = 0;
        breakTickCounter = 0;
        obsidianTickCounter = 0;
        meleeTickCounter = 0;
        positionTickCounter = 0;
        meleeBreakDelay = 0;
        resetAnchorState();
        anchorTickCounter = 0;
        defendTickCounter = 0;
        cachedTarget = null;
        cachedCrystals = null;
        cachedCollidableEntities = null;
        lastTargetPos = null;
        clearRecentTeleports();
        clearThreatTracking();
        meleeHitCount = 0;
        noKBHitCount = 0;
        autoDetectedNoKB = false;
        lastMeleeTarget = null;
        pendingKBCheck = false;
        Mcclient.LOGGER.info("水晶PvP {}", enabled ? "启用" : "禁用");
    }

    public ExtremeMode getExtremeMode() { return extremeMode; }
    public boolean isExtremeEnabled() { return extremeMode != ExtremeMode.OFF; }
    public String getExtremeModeLabel() { return extremeMode.label(); }
    public double getDashCaSpeed() { return dashCaSpeed; }
    public void setDashCaSpeed(double value) { dashCaSpeed = Math.max(0.25, Math.min(10.0, value)); }
    public double getDashCaAverageSpeed() { return dashCaAverageSpeed; }
    public void setDashCaAverageSpeed(double value) { dashCaAverageSpeed = Math.max(0.0, Math.min(10.0, value)); }
    public int getDashCaMinTravelTicks() { return dashCaMinTravelTicks; }
    public void setDashCaMinTravelTicks(int value) { dashCaMinTravelTicks = Math.max(0, Math.min(200, value)); }
    public boolean isDashCaScramble() { return dashCaScramble; }
    public void setDashCaScramble(boolean value) { dashCaScramble = value; }
    public String cycleExtremeMode() {
        ExtremeMode[] modes = ExtremeMode.values();
        extremeMode = modes[(extremeMode.ordinal() + 1) % modes.length];
        extremeTickCounter = 0;
        extremeOffsetIndex = 0;
        extremeBurstIndex = 0;
        // #region agent log
        debugPlacementLog("H0,H1,H2", "CrystalPvpManager.cycleExtremeMode", "extreme mode cycled",
            "\"mode\":\"" + extremeMode.label() + "\"");
        // #endregion
        Mcclient.LOGGER.info("离谱CPVP模式切换到 {}", extremeMode.label());
        return extremeMode.label();
    }

    public boolean isAutoPlace() { return autoPlace; }
    public void toggleAutoPlace() { autoPlace = !autoPlace; }

    public boolean isAutoBreak() { return autoBreak; }
    public void toggleAutoBreak() { autoBreak = !autoBreak; }

    public boolean isAutoAttack() { return autoAttack; }
    public void toggleAutoAttack() { autoAttack = !autoAttack; }

    public boolean isAutoObsidian() { return autoObsidian; }
    public void toggleAutoObsidian() { autoObsidian = !autoObsidian; }

    public boolean isAutoPosition() { return autoPosition; }
    public void toggleAutoPosition() { autoPosition = !autoPosition; }

    public boolean isPearlPosition() { return pearlPosition; }
    public void setPearlPosition(boolean v) { pearlPosition = v; }

    public boolean isAutoAnchor() { return autoAnchor; }
    public void toggleAutoAnchor() { autoAnchor = !autoAnchor; }
    public int getAnchorState() { return anchorState; }

    public boolean isAutoTotem() { return autoTotem; }
    public void toggleAutoTotem() { autoTotem = !autoTotem; }

    public boolean isAutoReplenish() { return autoReplenish; }
    public void toggleAutoReplenish() { autoReplenish = !autoReplenish; }

    public boolean isHideExplosion() { return hideExplosion; }
    public void toggleHideExplosion() { hideExplosion = !hideExplosion; }

    public boolean isAutoDefend() { return autoDefend; }
    public void toggleAutoDefend() { autoDefend = !autoDefend; }

    public boolean isNoKBMode() { return noKBMode; }
    public void toggleNoKBMode() { noKBMode = !noKBMode; }

    public boolean isAutoGapple() { return autoGapple; }
    public void toggleAutoGapple() { autoGapple = !autoGapple; }

    public boolean isAggressive() { return aggressive; }
    public void toggleAggressive() { aggressive = !aggressive; }

    public double getGappleHealth() { return gappleHealth; }
    public void setGappleHealth(double v) { gappleHealth = Math.max(1.0, Math.min(40.0, v)); }

    public double getPlaceRange() { return placeRange; }
    public void setPlaceRange(double v) { placeRange = Math.max(1.0, Math.min(10.0, v)); }

    public double getBreakRange() { return breakRange; }
    public void setBreakRange(double v) { breakRange = Math.max(1.0, Math.min(10.0, v)); }

    public double getTargetRange() { return targetRange; }
    public void setTargetRange(double v) { targetRange = Math.max(3.0, Math.min(30.0, v)); }

    public double getMinDamage() { return minDamage; }
    public void setMinDamage(double v) { minDamage = Math.max(0.0, Math.min(40.0, v)); }

    public double getMaxSelfDamage() { return maxSelfDamage; }
    public void setMaxSelfDamage(double v) { maxSelfDamage = Math.max(0.0, Math.min(40.0, v)); }

    public int getPlaceDelay() { return placeDelay; }
    public void setPlaceDelay(int v) { placeDelay = Math.max(0, Math.min(20, v)); }

    public int getBreakDelay() { return breakDelay; }
    public void setBreakDelay(int v) { breakDelay = Math.max(0, Math.min(20, v)); }

    public boolean isAntiSuicide() { return antiSuicide; }
    public void toggleAntiSuicide() { antiSuicide = !antiSuicide; }

    public boolean isFacePlace() { return facePlace; }
    public void toggleFacePlace() { facePlace = !facePlace; }

    public double getFacePlaceHealth() { return facePlaceHealth; }
    public void setFacePlaceHealth(double v) { facePlaceHealth = Math.max(1.0, Math.min(40.0, v)); }

    public String getFormattedStatus() {
        if (!enabled) return "关闭";
        StringBuilder sb = new StringBuilder();
        if (autoPosition) sb.append(pearlPosition ? "珠" : "位");
        if (autoAttack) sb.append("击");
        if (autoObsidian) sb.append("黑");
        if (autoPlace) sb.append("放");
        if (autoBreak) sb.append("破");
        if (autoAnchor) sb.append("锚");
        if (aggressive) sb.append("猛");
        if (extremeMode != ExtremeMode.OFF) sb.append("§d离");
        if (autoDefend) sb.append("防");
        if (noKBMode) sb.append("抗");
        else if (autoDetectedNoKB) sb.append("抗*");
        if (underSustainedAttack) sb.append("§c高频");
        sb.append(String.format(" R%.1f", Math.max(placeRange, breakRange)));
        return sb.toString();
    }
}
