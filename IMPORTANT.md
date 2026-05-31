# IMPORTANT

所有干的事情都需要写到 `dlog`。

## 2026-05-24 research notes

- Minecraft Java 1.21.11 is listed by PrismarineJS `minecraft-data` as protocol ID `774`, data version `4671`, Java version `21`, release date `2025-12-09`.
- PrismarineJS `node-minecraft-protocol` merged 1.21.11 support and changed its default/supported versions to include `1.21.11`; this is useful as an external protocol reference for packet shape comparisons.
- Fabric 1.21.11 documentation recommends using Fabric API events instead of direct mixins where possible. For world rendering, `WorldRenderEvents` exposes ordered callbacks such as `START`, `AFTER_SETUP`, `BEFORE_ENTITIES`, `AFTER_ENTITIES`, `BEFORE_BLOCK_OUTLINE`, `AFTER_TRANSLUCENT`, `LAST`, and `END`.
- `WorldRenderContext` exposes render state such as the world renderer, matrix state, camera/frustum, and consumer providers; some buffers are only valid in the middle render events.
- Crystal PvP relies on placing end crystals on obsidian or bedrock, then detonating them while balancing target damage against self damage.
- Obsidian is both an attack setup block for crystals and a defensive/topblocking block that can deny opponents crystal placement.
- Respawn anchors use glowstone blocks as charge fuel, up to 4 charges. Outside their intended safe respawn use, anchor PvP techniques place an anchor near the enemy, charge it with glowstone, then trigger its explosion.
- Anchor PvP should treat glowstone as a follow-up fuel for an already placed respawn anchor, not as a substitute block to place where obsidian or an anchor is intended.

