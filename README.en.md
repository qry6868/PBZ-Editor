# PBZ Editor

[简体中文](README.md) | English

[![Windows build](https://github.com/qry6868/PBZ-Editor/actions/workflows/build.yml/badge.svg)](https://github.com/qry6868/PBZ-Editor/actions/workflows/build.yml)

Edit your inventory, fill gaps in map collections, and check or unlock Steam achievements in one app. Free and open source for Windows x64, with English and Simplified Chinese interfaces.

**[Windows downloads and release notes](https://github.com/qry6868/PBZ-Editor/releases)**

Extract the entire archive and run `PBZ-Editor.exe`. If you used the standalone achievement tool, you can now click **Steam achievements** in the toolbar.

**v0.6.0 Overview** shows missing equipment and progress for eight map regions. Click a region for details. Open **Inventory** to edit individual items or mark favorites.

- **Missing gear.** Review one category or choose **Add all missing**. Bulk actions skip internal variants and quest items. Map totals use saved pickups for the current cycle.
- **Max upgrades.** Select owned weapons and review targets based on upgrade data and reacquisition counts. Higher grades and tempering are preserved. Check **Tempering materials** for shortages.
- **Outfits.** Add an outfit, select it on the right and click **Wear**. All slots share the wardrobe. Wulin Legend and Blood-Steel Form can be edited offline. In-game visibility still needs testing.
- **Save and restore.** Undo a whole batch or review changes before saving. **Compare saves** shows slot, inventory and map differences. Restoring replaces the entire file after a new backup.
- **Updates.** Open **More** to check manually or enable startup checks. This option is off by default. It queries public GitHub releases without sending save data. The sidebar shows **New items only** after detecting additions to your game catalog.

The project started with a missed accessory, **Arrowward**. The example below shows how to add it to your inventory.

## A quick look

These are captures of the actual app using a generated demo inventory. The file is called `PBZ-Demo.sav`; no player progress appears here.

**1. Find an item.** Browse categories on the left, search by name or filter by map. Your inventory sits on the right.

![Item library and inventory overview using a generated DEMO save](docs/screenshots/01-browse.en-US.png)

**2. Add it and adjust its values.** Here, Arrowward is found through the Village of Lu filter, added to the inventory and upgraded to +1. The top bar shows one unsaved change.

![Arrowward added through the map filter and upgraded, with an unsaved change](docs/screenshots/02-edit.en-US.png)

**3. Save when you're ready.** Material quantities accept a target value directly. After clicking **Save changes**, the bottom message confirms the save and automatic backup.

![Demo material quantity set to 20, with saving and automatic backup confirmed](docs/screenshots/03-saved.en-US.png)

## Give it a try

1. Download `PBZ-Editor-0.6.0-windows-x64.zip`, **extract the whole archive**, and exit the game to the desktop.
2. Run `PBZ-Editor.exe`. It usually finds the game and save for you. If it doesn't, choose them manually; if several accounts appear, pick your own progress.
3. Search the item library by name, or browse by category and map. Select an item and click **Add to inventory**.
4. Adjust its quantity or level on the right, then click **Save changes** in the top corner.

No Python installation or manual DLL setup needed. The first launch takes a little time to prepare item data and icons from your installed game; later launches use the cache. Pick **`windows-x64.zip`** on the download page. The `Source code` archives are for people who want to work on the code.

Switch between **简体中文 / English** at the top. Pending edits stay with you, and the app remembers your language next time.

After a blocked save attempt, close the game. The editor will check for new progress. If prompted, choose **Reload save**. Independent edits stay in the draft. Conflicts keep the latest progress. Review the original targets before saving.

## Steam achievements

Sign in to Steam and click **Steam achievements** in the toolbar. The editor checks the signed-in account and selects all locked achievements by default. Review the account and selection, click **Unlock selected**, then confirm. The editor submits the selection to Steam and keeps your inventory draft open. Inventory and map editing work offline.

## Map collection

Select a save slot and open **Map collection** from the toolbar. Review the eight regions that count toward map collection in the game. Choose one region or **All maps**, then use **Fill and save** to repair eligible entries with one automatic backup.

Blackstone and Sha-Chi Amber repairs update the pickup records and preserve their inventory quantities. Bells, challenges and entries that require further verification appear under **Entries requiring other action**. Batch saving and rescanning were verified with an isolated Steam build **26936481** save. [Validation scope and limits](docs/validation.en.md)

## What you can edit

Steam build **26936481** has **799 editable entries**, including 33 main weapon and 27 phantom weapon entries, accessories, items, materials, medicines and full outfits. Names, descriptions and icons come from your installed game. You can search by the original table name or internal ID when translations are missing.

While you're choosing items and changing values, edits stay in the preview. **The save file changes only when you save.** Undo is available, and you can export to a separate copy if you'd like to try things out first. Each write gets an automatic backup; open **Backups** at the top to find it.

A few things to keep in mind:

- **Adding a quest item doesn't complete its quest.** The editor doesn't replay story events.
- **Medicine uses still follow the game's rules.** Loading may refill them, so arbitrary counts aren't guaranteed to stay exactly as entered.
- A map association isn't necessarily the only place to get an item. Full outfits are recorded in the shared wardrobe.

Five sample categories passed a game load, manual save, exit and readback in v0.2.0. For v0.3.1, we tested conflict recovery on an isolated save from Steam build **26367565** and confirmed the updated Blackstone fragment count in the game inventory. [Validation scope and limits](docs/validation.en.md)

## What happens after a game update?

Open the editor as usual. Relocated key material or changed item values can continue working when format checks pass. A changed item schema makes only that category read-only. Unavailable map data doesn't stop search or category browsing.

A save layout that can be fully read but isn't supported for writing opens read-only. If decryption or complete parsing fails, the editor explains why and stops. There is no build selector or force-write override. See [automatic compatibility](docs/compatibility.en.md) for the details.

## Updates and backups

Settings, caches and backups live in `%LOCALAPPDATA%\PBZ-Editor` by default. To upgrade, extract the complete new version and run its EXE. Keep the application folder together; copying just the EXE won't work.

Prefer to keep everything beside the app? Create an empty `portable.flag` next to the EXE. This enables portable mode, with data in the adjacent `.local` folder. Keep that folder when upgrading.

## Help improve it

Missing item, unexpected value, or a step that feels awkward? [Open an issue](https://github.com/qry6868/PBZ-Editor/issues/new/choose). Include the editor version, game build, steps and error text so it's easier to reproduce. **Please leave saves and complete private logs out of public reports.**

If you'd like to change the code, start with the [build guide](docs/building.en.md). The editor leaves game installation files alone. Apart from the UI screenshots in the docs, no extracted game images or full game text are distributed in the repository or runtime. Player saves aren't included either.

This is a community project, unaffiliated with the game developer. Project code is [MIT licensed](LICENSE); bundled components are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
