# Validation scope

[简体中文](validation.zh-CN.md)

For v0.6.0 on Steam build **26936481**, two isolated saves gained 19 and 25 missing gear records and 50 weapon upgrades each. Both passed file readback for switching from Wulin Legend to Blood-Steel Form. Restoring each backup reproduced the original bytes. In-game outfit visibility and NG+ upgrade behavior remain untested.

There are 799 editable records out of 844. Overview tracks 154 gear and outfit records, excluding internal weapons and the hat variant. Base upgrade limits use local upgrade tables and observed weapon ranks. The reacquisition rule follows this [NG+ reference](https://phantombladezerocodex.com/new-game-plus). Native rank 1 appears as +0 in the editor.

For v0.5.0 on Steam build **26936481**, two isolated saves passed addition, upgrade, file readback and backup restoration checks covering 33 main weapon and 27 phantom weapon entries. Untouched slot ciphertext matched. Simulated updates covered patch precedence and the new item filter. The integrated dialog read 66 Steam achievements. Batch unlocking used mock data. Individual in-game weapon behavior remains unverified.

Steam build **26266538** is the reference environment. Since v0.3.0, the editor checks file compatibility after game updates. Tests use synthetic data and isolated copies. No player saves, private raw reports or private screenshots are published. README screenshots use generated demo inventories.

| Area | Evidence and boundary |
| --- | --- |
| Automated tests | Synthetic saves cover read/write boundaries, backups, external changes, untouched slots, UI behavior and language switching; they run without game resources |
| Local game resources | 844 catalog entries, 799 editable entries and 714 item icons; compared against the local baseline using installed game text and map data |
| File roundtrip | Disposable copies passed edits, export, backup, restore and independent decoder checks; unrelated JSON and untouched slots were checked |
| Map collection | The packaged v0.4.0 editor scanned eight map regions using Steam build **26936481** data and an isolated save. Readback confirmed one repair per region, one exact backup and unchanged ciphertext for the other slots. The in-game map panel still needs a separate test |
| Game readback | Five categories passed load, manual save, exit and readback in v0.2.0. For v0.3.1, an isolated save from Steam build **26367565** was used to verify save conflict recovery and confirm a count of 7 Blackstone fragments in the game inventory |
| Automatic compatibility | Synthetic cases cover EXE changes, key relocation/rotation, future containers, category failures and updates during checks; reference resources also receive in-memory value-change and layout-corruption checks |
| Packaged app | Locally checked fresh data, Chinese/space paths, minimal PATH, portable mode, migration, subsequent launch, backup-preserving upgrades and error handling |
| Clean computer | No second Windows PC or clean VM was available; not tested |
| GitHub build | The workflow is manually triggered. See Actions for its result; CI without the game is not in-game validation |

## Known limitations

- Medicine uses follow equipment and refill rules. A previous load/save refilled 1 use to 2. The successful roundtrip verified 2 uses in an equipped slot; arbitrary counts are not guaranteed to remain unchanged.
- Full outfits update the account-wide wardrobe. Internal hair and body meshes are not unlockable outfits. Outfit appearance has not been verified item by item.
- Catalog and save-schema support do not verify every item's effects, quests, achievements or acquisition flow. Adding a quest item does not replay quest events.
- Some map relationships come from the game's debug region lists and establish association only. Missing relationships remain unassigned.
- Missing English names, descriptions or map labels retain the original name or ID rather than an invented translation.
- Automatic checks establish decryption, container and relevant field-layout compatibility. Identical layouts with changed game behavior still require that build's in-game readback tests.
- This unsigned app may show a Windows publisher prompt. Use this repository's Release and verify SHA256SUMS.txt. Disabling system protection is not required.

`release-manifest.json` records dependency, decoder and executable fingerprints. A local build marks five-sample game readback as passed only when private validation fingerprints exactly match the save implementation and decoder. Third-party or CI builds default to `NOT_TESTED`. Raw validation records are never bundled.
