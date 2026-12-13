# RimBench 实机数值与三档独立 BT Elo 异常解算报告

- **合并数据目录**：`C:\Users\Zyszhao\AppData\LocalLow\Ludeon Studios\RimWorld by Ludeon Studios\RimBench\outbox\full86_prescan, C:\Users\Zyszhao\AppData\LocalLow\Ludeon Studios\RimWorld by Ludeon Studios\RimBench\outbox\full86_range_all, C:\Users\Zyszhao\AppData\LocalLow\Ludeon Studios\RimWorld by Ludeon Studios\RimBench\outbox\full86_range_legendary_deep, C:\Users\Zyszhao\AppData\LocalLow\Ludeon Studios\RimWorld by Ludeon Studios\RimBench\outbox\full86_arena_1500, C:\Users\Zyszhao\AppData\LocalLow\Ludeon Studios\RimWorld by Ludeon Studios\RimBench\outbox\full86_arena_4000, C:\Users\Zyszhao\AppData\LocalLow\Ludeon Studios\RimWorld by Ludeon Studios\RimBench\outbox\full86_arena_10000`
- **实机打靶记录**：`20608` 条 ｜ **Arena 斗蛐蛐**：`4182` 局 ｜ **KillboxEvP**：`280` 局 ｜ **检出异常**：`1471` 项

## 一、先期自检：加速步进（FastStepper）保真度验证

- 结论：**DRIFT WARNING: Timing drift 14.29% (thr 2.00%), mean damage drift 35.28% (thr 5.00%)!**
| 用例 | 种子 | 1x 耗时(tick) | Fast 耗时(tick) | 1x 伤害 | Fast 伤害 | 伤害偏差% | 严格一致 |
|---|---:|---:|---:|---:|---:|---:|---|
| Range:Gun_AssaultRifle#1 | 20261309 | 900 | 900 | 50.0 | 56.0 | 10.71% | ⚠️ |
| Range:Gun_AssaultRifle#2 | 20261326 | 900 | 900 | 5.0 | 17.0 | 70.59% | ⚠️ |
| Range:Gun_AssaultRifle#3 | 20261346 | 900 | 900 | 27.0 | 6.0 | 77.78% | ⚠️ |
| Range:Rukaya_LaserRifle[ActiveMatter] | 20261410 | 900 | 900 | 431.1 | 387.6 | 10.08% | ⚠️ |
| Arena:Pirate@1500 | 20261511 | 2400 | 2400 | 1154.4 | 1070.8 | 7.25% | ⚠️ |

## 二、47 主力派系三档独立 Bradley-Terry Elo 榜（Empire = 1000）

| # | 派系 | 模组 | 1500pt | 5500pt | 10000pt | **综合 Elo ± 95%CI** | 胜率 | 四象限 | 波动 |
|---:|---|---|---:|---:|---:|---:|---:|---|---|
| 1 | `Fusang_Hidden` | Raven Race - Embers in Shadow | 1981.4 (±248) | - | 1904.0 (±322) | **1942.7 ± 203.2** | 97.3% | 真·超模精英 | 稳健 |
| 2 | `MooseTribe` | Moosesian race | 1897.2 (±218) | - | 1767.0 (±264) | **1832.1 ± 171.3** | 95.3% | 真·超模精英 | 稳健 |
| 3 | `Tailin_Faction` | tailin race1.2.3 | 1770.1 (±184) | - | 1664.9 (±233) | **1717.5 ± 148.5** | 92.3% | 真·超模精英 | 稳健 |
| 4 | `SR_Faction` | SnowRabbit Race Beta | 1507.4 (±141) | - | 1904.0 (±322) | **1705.7 ± 175.7** | 88.0% | 人海·低定价怪 | 稳健 |
| 5 | `Mincho_Faction` | Mincho, The Mint Choco Slime ~ HAR ver. | 1718.3 (±174) | - | 1510.5 (±198) | **1614.4 ± 131.8** | 89.3% | 人海·低定价怪 | 稳健 |
| 6 | `Heyra_TradFaction` | Heyra the Horned (Revived) | 1602.5 (±154) | - | 1407.9 (±183) | **1505.2 ± 119.4** | 85.0% | 人海·低定价怪 | 稳健 |
| 7 | `Celes_BeaconFaction` | [ACS]Celestia Race | 1602.5 (±154) | - | 1352.6 (±176) | **1477.5 ± 116.8** | 84.0% | 人海·低定价怪 | 稳健 |
| 8 | `Astarer_Court` | Astar Race Beta | 1465.1 (±136) | - | 1467.5 (±191) | **1466.3 ± 117.3** | 82.0% | 人海·低定价怪 | 稳健 |
| 9 | `EponicKingdomFaction` | Epona Dynastic Rise | 1415.8 (±131) | - | 1467.5 (±191) | **1441.7 ± 115.8** | 80.3% | 真·超模精英 | 稳健 |
| 10 | `NY_SmeltedLoongUnion` | 中式龙娘——冶龍 SMELTED LOONG | 1343.7 (±124) | - | 1427.2 (±185) | **1385.5 ± 111.4** | 77.0% | 真·超模精英 | 稳健 |
| 11 | `SEC_Faction_Local_Secretary_Nexus` | Secretary Nexus a clone race | 1232.5 (±115) | - | 1427.2 (±185) | **1329.8 ± 108.9** | 72.3% | 人海·低定价怪 | 稳健 |
| 12 | `AxolotlWanderingDynasty` | MoeLotl Race | 1397.0 (±129) | - | 1235.2 (±164) | **1316.1 ± 104.4** | 75.3% | 人海·低定价怪 | 稳健 |
| 13 | `LapinEmpire` | Lapin_Race | 1397.0 (±129) | - | 1235.2 (±164) | **1316.1 ± 104.4** | 75.3% | 人海·低定价怪 | 稳健 |
| 14 | `ROH` | Horan, The tiny tiger race | 1387.8 (±128) | - | 1143.5 (±157) | **1265.7 ± 101.4** | 73.0% | 人海·低定价怪 | 稳健 |
| 15 | `Rukaya_BrokenStarCorps` | Rukaya Race | 1224.1 (±93) | - | 1241.4 (±137) | **1232.8 ± 82.9** | 70.7% | 人海·低定价怪 | 偏科 |
| 16 | `AR_Faction_NPC` | Aliaile Race | 1175.6 (±111) | - | 1114.3 (±156) | **1144.9 ± 95.6** | 63.3% | 真·超模精英 | 稳健 |
| 17 | `Cinder_OutlanderCivil` | Cinders of the Embergarden | 1053.7 (±105) | - | 1235.2 (±164) | **1144.5 ± 97.5** | 59.7% | 真·超模精英 | 稳健 |
| 18 | `Cinder_ESDSP` | Cinders of the Embergarden | 641.3 (±118) | - | 1488.6 (±195) | **1064.9 ± 113.7** | 42.0% | 真·超模精英 | 稳健 |
| 19 | `YuranNPC` | Yuran race | 1035.6 (±104) | - | 1057.6 (±152) | **1046.6 ± 92.4** | 54.7% | 人海·低定价怪 | 稳健 |
| 20 | `RaphaelCult` | Monolyn Race | 1035.6 (±104) | - | 1043.8 (±152) | **1039.7 ± 92.1** | 54.3% | 真·超模精英 | 稳健 |
| 21 | `Venarium_Wanderer` | Venarium Race | 1103.2 (±107) | - | 923.9 (±148) | **1013.5 ± 91.5** | 55.0% | 人海·低定价怪 | 稳健 |
| 22 | `Empire` | 原版帝国 (Empire基准) | 1000.0 (±0) | - | 1000.0 (±0) | **1000.0 ± 0.0** | 50.5% | 人海·低定价怪 | 稳健 |
| 23 | `Milira_Faction` | Milira Race | 752.9 (±108) | - | 1235.2 (±164) | **994.0 ± 98.4** | 42.7% | 虚标精英·亏模贵族 | 稳健 |
| 24 | `Korossa_Dominion` | Korossa: scorched brass | 1196.5 (±112) | - | 706.7 (±153) | **951.6 ± 94.8** | 54.0% | 虚标精英·亏模贵族 | 稳健 |
| 25 | `Wolfein_Faction_MegaCorp` | Wolfein Race | 953.9 (±103) | - | 936.9 (±149) | **945.4 ± 90.4** | 47.0% | 虚标精英·亏模贵族 | 稳健 |
| 26 | `BoriFaction` | Bori race | 936.7 (±103) | - | 859.9 (±148) | **898.3 ± 90.1** | 44.0% | 虚标精英·亏模贵族 | 稳健 |
| 27 | `Rukaya_DrifterAlliance` | Rukaya Race | 863.1 (±83) | - | 893.3 (±119) | **878.2 ± 72.5** | 41.7% | 纯杂鱼/偏弱群架 | 偏科 |
| 28 | `Rakinia` | NewRatkinPlus | 1059.8 (±105) | - | 693.5 (±154) | **876.6 ± 93.0** | 46.7% | 纯杂鱼/偏弱群架 | 稳健 |
| 29 | `Milira_AngelismChurch` | Milira Race | 838.5 (±104) | - | 859.9 (±148) | **849.2 ± 90.6** | 38.3% | 虚标精英·亏模贵族 | 稳健 |
| 30 | `Pirate` | Core | 947.9 (±77) | - | 733.4 (±105) | **840.6 ± 64.9** | 39.6% | 纯杂鱼/偏弱群架 | 稳健 |
| 31 | `Moyo2_HavenFaction` | Moyo2.0-Blood stained business | 867.7 (±104) | - | 771.2 (±150) | **819.5 ± 91.0** | 37.7% | 虚标精英·亏模贵族 | 偏科 |
| 32 | `Roren_RorensiaFaction` | Roren, The People of Rorensia [Race Mod] [1.6] | 850.2 (±104) | - | 732.7 (±151) | **791.5 ± 91.8** | 35.7% | 虚标精英·亏模贵族 | 稳健 |
| 33 | `MRF_Hyperborea` | Maru Race | 913.7 (±103) | - | 666.7 (±155) | **790.2 ± 93.2** | 37.7% | 虚标精英·亏模贵族 | 稳健 |
| 34 | `VV_ViviFederation` | Vivi Race | 908.0 (±103) | - | 653.0 (±157) | **780.5 ± 93.7** | 37.0% | 纯杂鱼/偏弱群架 | 稳健 |
| 35 | `NivarianSurvivorTeam` | Nivarian Race | 838.5 (±104) | - | 680.2 (±154) | **759.4 ± 93.2** | 33.7% | 纯杂鱼/偏弱群架 | 稳健 |
| 36 | `Rabbitish` | Rabbie The Moonrabbit race | 838.5 (±104) | - | 653.0 (±157) | **745.8 ± 94.1** | 33.0% | 虚标精英·亏模贵族 | 稳健 |
| 37 | `AntyHive` | Anty the war ant race | 678.6 (±114) | - | 745.6 (±151) | **712.1 ± 94.5** | 27.0% | 虚标精英·亏模贵族 | 稳健 |
| 38 | `Kiiro_Faction` | Kiiro Race | 746.5 (±109) | - | 666.7 (±155) | **706.6 ± 94.9** | 28.3% | 纯杂鱼/偏弱群架 | 稳健 |
| 39 | `Bori_WC_Faction` | Bori race | 814.7 (±105) | - | 595.8 (±162) | **705.2 ± 96.7** | 30.3% | 虚标精英·亏模贵族 | 稳健 |
| 40 | `Mechanoid` | Core | 751.6 (±81) | - | 603.8 (±111) | **677.7 ± 68.7** | 26.2% | 虚标精英·亏模贵族 | 稳健 |
| 41 | `PAS_Faction_FukurouExpress` | Passer Race | 609.2 (±122) | - | 420.5 (±193) | **514.9 ± 114.0** | 17.0% | 纯杂鱼/偏弱群架 | 稳健 |
| 42 | `Miho_Faction_Megacorp` | Miho, the celestial fox | 600.8 (±123) | - | 398.3 (±198) | **499.5 ± 116.6** | 16.3% | 虚标精英·亏模贵族 | 稳健 |
| 43 | `Mugirl_GiantCorporation` | Mugirl Race | 902.3 (±103) | - | 55.6 (±319) | **478.9 ± 167.5** | 28.3% | 虚标精英·亏模贵族 | 稳健 |
| 44 | `HawkiriaEmpire` | Hawkia Race Mod | 600.8 (±123) | - | 293.8 (±228) | **447.3 ± 129.7** | 15.0% | 虚标精英·亏模贵族 | 稳健 |
| 45 | `CC_ChapchuCity` | ChapChu - 찹츄 (베타) | 556.1 (±129) | - | -118.8 (±389) | **218.7 ± 205.0** | 10.3% | 纯杂鱼/偏弱群架 | 稳健 |
| 46 | `OA_RK_Faction` | [OA]Ratkin Faction: Oberonia aurea | 254.5 (±207) | - | -118.8 (±389) | **67.8 ± 220.4** | 3.3% | 纯杂鱼/偏弱群架 | 稳健 |
| 47 | `HYEmpire` | Haeyang Race | 254.5 (±207) | - | -189.9 (±422) | **32.3 ± 234.9** | 3.0% | 纯杂鱼/偏弱群架 | 稳健 |

### 2.1 23 副派系跨档保守 BT Elo 榜

| # | 派系 | 模组 | 局数 | **跨档 Elo ± 95%CI** | 胜率 | 四象限 |
|---:|---|---|---:|---:|---:|---|
| 1 | `EponicUnicornFaction` | Epona Dynastic Rise | 15 | **1728.0 ± 693.8** | 100.0% | 真·超模精英 |
| 2 | `HYCivil` | Haeyang Race | 15 | **1728.0 ± 693.8** | 100.0% | 真·超模精英 |
| 3 | `Heyra_RenoFaction` | Heyra the Horned (Revived) | 15 | **1525.6 ± 415.1** | 96.7% | 人海·低定价怪 |
| 4 | `SR_ClanFaction` | SnowRabbit Race Beta | 15 | **1425.0 ± 332.5** | 93.3% | 人海·低定价怪 |
| 5 | `SR_SophoditeFaction` | SnowRabbit Race Beta | 15 | **1298.7 ± 263.6** | 86.7% | 人海·低定价怪 |
| 6 | `Korossa_Fallers` | Korossa: scorched brass | 15 | **1138.0 ± 213.9** | 73.3% | 真·超模精英 |
| 7 | `SEC_Faction_AlfausUnion` | Secretary Nexus a clone race | 15 | **1138.0 ± 213.9** | 73.3% | 人海·低定价怪 |
| 8 | `Heyra_Rong_Faction` | Heyra the Horned (Revived) | 15 | **1045.7 ± 198.9** | 63.3% | 人海·低定价怪 |
| 9 | `MooseChurch` | Moosesian race | 15 | **962.9 ± 192.5** | 53.3% | 虚标精英·亏模贵族 |
| 10 | `EponicRobberFaction` | Epona Dynastic Rise | 15 | **936.2 ± 191.8** | 50.0% | 虚标精英·亏模贵族 |
| 11 | `HawkiriaCommunistUnion` | Hawkia Race Mod | 15 | **936.2 ± 191.8** | 50.0% | 纯杂鱼/偏弱群架 |
| 12 | `Roren_RorensiaFactionReligion` | Roren, The People of Rorensia [Race Mod] [1.6] | 15 | **936.2 ± 191.8** | 50.0% | 虚标精英·亏模贵族 |
| 13 | `UrielCult` | Monolyn Race | 15 | **936.2 ± 191.8** | 50.0% | 虚标精英·亏模贵族 |
| 14 | `MRF_HyperboreaA` | Maru Race | 15 | **909.6 ± 191.9** | 46.7% | 虚标精英·亏模贵族 |
| 15 | `UNT` | Horan, The tiny tiger race | 15 | **909.6 ± 191.9** | 46.7% | 纯杂鱼/偏弱群架 |
| 16 | `MRF_HyperboreaB` | Maru Race | 15 | **855.9 ± 194.1** | 40.0% | 虚标精英·亏模贵族 |
| 17 | `Moyo2_CartelFaction` | Moyo2.0-Blood stained business | 15 | **828.4 ± 196.5** | 36.7% | 纯杂鱼/偏弱群架 |
| 18 | `AntyHive_B` | Anty the war ant race | 15 | **800.1 ± 199.7** | 33.3% | 虚标精英·亏模贵族 |
| 19 | `AntyHive_C` | Anty the war ant race | 15 | **800.1 ± 199.7** | 33.3% | 虚标精英·亏模贵族 |
| 20 | `Wolfein_Faction_Rebel` | Wolfein Race | 15 | **800.1 ± 199.7** | 33.3% | 虚标精英·亏模贵族 |
| 21 | `ProtyHive` | Anty the war ant race | 15 | **671.0 ± 227.1** | 20.0% | 纯杂鱼/偏弱群架 |
| 22 | `Miho_Faction_Supremacist` | Miho, the celestial fox | 15 | **631.5 ± 240.2** | 16.7% | 虚标精英·亏模贵族 |
| 23 | `Lapin_Turncoat` | Lapin_Race | 15 | **166.5 ± 691.3** | 0.0% | 虚标精英·亏模贵族 |

## 三、独立 R4-B KillboxEvP 攻防破阵榜（Top 30）

| # | 袭击派系 | 局数 | 破阵率 | 守军损失 | 建筑损毁 | 场均即死 | EvP 帝国指数 |
|---:|---|---:|---:|---:|---:|---:|---:|
| 1 | `SEC_Faction_AlfausUnion` | 4 | 100.0% | 100.0% | 4681 | 2.75 | **134.2** |
| 2 | `SEC_Faction_Local_Secretary_Nexus` | 4 | 100.0% | 100.0% | 6993 | 16.50 | **134.2** |
| 3 | `Venarium_Wanderer` | 4 | 100.0% | 100.0% | 7436 | 1.50 | **134.2** |
| 4 | `Milira_AngelismChurch` | 4 | 100.0% | 100.0% | 12017 | 1.75 | **134.2** |
| 5 | `Pirate` | 4 | 100.0% | 100.0% | 15034 | 6.50 | **134.2** |
| 6 | `MooseTribe` | 4 | 100.0% | 100.0% | 6788 | 4.00 | **134.2** |
| 7 | `HawkiriaCommunistUnion` | 4 | 100.0% | 100.0% | 3996 | 1.50 | **130.5** |
| 8 | `Korossa_Dominion` | 4 | 100.0% | 100.0% | 4693 | 0.25 | **129.9** |
| 9 | `Celes_BeaconFaction` | 4 | 100.0% | 100.0% | 2770 | 3.25 | **128.6** |
| 10 | `Korossa_Fallers` | 4 | 100.0% | 100.0% | 4355 | 0.50 | **127.9** |
| 11 | `Tailin_Faction` | 4 | 100.0% | 100.0% | 2808 | 1.75 | **119.4** |
| 12 | `Roren_RorensiaFactionReligion` | 4 | 100.0% | 100.0% | 3768 | 0.00 | **118.4** |
| 13 | `ROH` | 4 | 100.0% | 100.0% | 3601 | 0.25 | **118.2** |
| 14 | `Rabbitish` | 4 | 100.0% | 100.0% | 3614 | 0.00 | **116.8** |
| 15 | `HYCivil` | 4 | 100.0% | 100.0% | 3272 | 0.25 | **114.8** |
| 16 | `LapinEmpire` | 4 | 100.0% | 100.0% | 2566 | 1.00 | **112.0** |
| 17 | `AR_Faction_NPC` | 4 | 100.0% | 100.0% | 2650 | 0.50 | **109.7** |
| 18 | `Rakinia` | 4 | 100.0% | 100.0% | 1449 | 2.50 | **109.7** |
| 19 | `YuranNPC` | 4 | 100.0% | 97.5% | 2558 | 0.75 | **108.4** |
| 20 | `UNT` | 4 | 100.0% | 100.0% | 2815 | 0.00 | **108.3** |
| 21 | `Wolfein_Faction_Rebel` | 4 | 100.0% | 90.0% | 3395 | 0.25 | **108.3** |
| 22 | `UrielCult` | 4 | 100.0% | 100.0% | 2756 | 0.00 | **107.6** |
| 23 | `Kiiro_Faction` | 4 | 100.0% | 95.0% | 2502 | 0.75 | **105.8** |
| 24 | `Wolfein_Faction_MegaCorp` | 4 | 100.0% | 95.0% | 2332 | 1.00 | **105.6** |
| 25 | `Heyra_RenoFaction` | 4 | 100.0% | 100.0% | 1468 | 1.75 | **105.1** |
| 26 | `Moyo2_HavenFaction` | 4 | 100.0% | 100.0% | 2365 | 0.25 | **105.1** |
| 27 | `Cinder_OutlanderCivil` | 4 | 100.0% | 100.0% | 2339 | 0.25 | **104.8** |
| 28 | `MRF_Hyperborea` | 4 | 100.0% | 100.0% | 1935 | 0.75 | **103.7** |
| 29 | `Mechanoid` | 4 | 100.0% | 95.0% | 1994 | 0.75 | **100.4** |
| 30 | `Empire` | 4 | 100.0% | 90.0% | 2774 | 0.00 | **100.0** |

## 四、双工况武器 Top 20
### 4.1 白板工况（Aim=1.0，骑士装甲）

1. `NY_LoongCannonFire[Normal]`: **650.96 DPS**
2. `Tailin_Gunpowder_Greatsword[Normal]`: **174.89 DPS**
3. `Tailin_Lucerne_hammer[Normal]`: **166.88 DPS**
4. `NY_PlumBlossomSword[Normal]`: **148.84 DPS**
5. `Raven_Weapon_GoheiMelee[Normal]`: **120.96 DPS**
6. `Raven_Weapon_AyayaFan[Normal]`: **116.72 DPS**
7. `Tailin_Electrostaff[Normal]`: **105.14 DPS**
8. `Tailin_Concussion_Maker[Normal]`: **90.87 DPS**
9. `NY_LoongFeatherSwordRed[Normal]`: **88.69 DPS**
10. `Rukaya_PlasmaShotgun[ActiveMatter]`: **88.65 DPS**
11. `SEC_Weapon_PAW_Autocannon_Killa[Normal]`: **85.50 DPS**
12. `Raven_Weapon_ImperialGreatsword[Normal]`: **83.56 DPS**
13. `SEC_Weapon_Thunder_Spear[Normal]`: **83.40 DPS**
14. `WFF_Anvilstaff[Normal]`: **81.34 DPS**
15. `Epona_Weapon_SteamClaymore[Normal]`: **74.18 DPS**
16. `Tailin_Executioner_s_sword[Normal]`: **64.83 DPS**
17. `Tailin_Two_Hands_Polemace[Normal]`: **58.97 DPS**
18. `WC_M_LENO[Normal]`: **51.26 DPS**
19. `W_Weapon_Melee_Sheathe[Normal]`: **51.21 DPS**
20. `WFF_Manchaser[Normal]`: **48.04 DPS**

### 4.2 极速夜战打蜈蚣工况（-99% 瞄准 + 暗黑战斗）

1. `SEC_Weapon_PAW_Autocannon_Killa[Normal]`: **1066.95 DPS**
2. `SEC_Weapon_PAW_Autocannon_Killa[Normal]`: **844.85 DPS**
3. `Tailin_Semi_Automatic_Shotgun[Normal]`: **566.00 DPS**
4. `WFF_Firefly[Normal]`: **438.55 DPS**
5. `Tailin_Semi_Automatic_Shotgun[Normal]`: **401.85 DPS**
6. `SEC_Weapon_Coil_Cannon[Normal]`: **373.40 DPS**
7. `WFF_Antrifle[Normal]`: **370.10 DPS**
8. `SEC_Weapon_PAW_Autocannon[Normal]`: **326.25 DPS**
9. `SEC_Weapon_Recoilless_Gun[Normal]`: **313.20 DPS**
10. `NY_PlumBlossomSword[Normal]`: **303.20 DPS**
11. `Tailin_Maschinenpistole[Normal]`: **292.90 DPS**
12. `SEC_Weapon_Coil_Cannon[Normal]`: **287.35 DPS**
13. `WFF_Anvilstaff[Normal]`: **284.13 DPS**
14. `WFF_Antlerbreaker[Normal]`: **248.05 DPS**
15. `SEC_Weapon_Coil_AssaultCannon[Normal]`: **241.95 DPS**
16. `Tailin_Frommer_Stop_long[Normal]`: **223.95 DPS**
17. `Astarer_Light_Machine_Gun[Normal]`: **221.95 DPS**
18. `Astarer_Light_Machine_Gun[Normal]`: **219.10 DPS**
19. `Epona_Weapon_Steamgatling[Normal]`: **214.09 DPS**
20. `Rukaya_AviationMachinegun[ActiveMatter]`: **214.05 DPS**