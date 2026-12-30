# OpenPower-Core

OpenPower-Core supplies the simulation engine, local server, desktop client
and the module API. Game logic and data live in separate repositories.

| Game | Repository | Module ID |
| --- | --- | --- |
| Original OpenPower | [OpenPower](https://github.com/Tymofii-Lytvynenko/OpenPower) | `base` |
| SuperPower 2 Free Play | [OpenPower-SP2](https://github.com/Tymofii-Lytvynenko/OpenPower-SP2) | `sp2` |

## Windows setup

Install Git and [uv](https://docs.astral.sh/uv/). Clone the engine and
the game you want to play into sibling directories. Keep the repository
names as directory names when extracting a ZIP.

```powershell
git clone https://github.com/Tymofii-Lytvynenko/OpenPower-Core.git
Set-Location OpenPower-Core
uv sync --locked --python 3.14 --no-dev
```

### Original game

From the engine directory run

```powershell
git clone https://github.com/Tymofii-Lytvynenko/OpenPower.git ../OpenPower
```

Use this configuration in `mods.json` in the engine directory.

```json
{
  "module_dirs": ["../OpenPower/modules"],
  "active_mods": ["base"]
}
```

### SP2 Free Play

The checked-in `mods.json` selects the sibling `OpenPower-SP2` folder.
Clone the module or extract its player ZIP alongside the engine.

```powershell
git clone https://github.com/Tymofii-Lytvynenko/OpenPower-SP2.git ../OpenPower-SP2
```

Follow the [SP2 first-run instructions](https://github.com/Tymofii-Lytvynenko/OpenPower-SP2#before-you-start)
to prepare a local game installation and starting save. To switch back
from the original game, use the following `mods.json`.

```json
{
  "module_dirs": ["../OpenPower-SP2/modules"],
  "active_mods": ["sp2"]
}
```

### Launch

After configuring the selected module, launch from the engine directory.

```powershell
& .\.venv\Scripts\python.exe .\main.py
```

## Development

Use `uv sync --locked --python 3.14 --extra dev` to install development
dependencies. The engine separates authoritative simulation and client
presentation. Modules contribute systems, schemas, commands and views
through explicit registration.

- [Architecture constraints](CONSTITUTION.md)
- [Client UI SDK](docs/client-ui-sdk.md)
- [SP2 session startup](docs/sp2-first-client.md)
- [Strategic map assets](docs/strategic-map-assets.md)
- [Example module](https://github.com/Tymofii-Lytvynenko/OpenPower/tree/main/modules/energy_crisis)

## License

[PolyForm Noncommercial License 1.0.0](LICENSE.md)
