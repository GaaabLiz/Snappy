# Configure application and interface settings

Open **Settings → Application** to change the general interface and log options.

## General

- **Working folder of Snappy** opens the application's data directory. Its location is chosen by Snappy for the current operating system and user.
- **Launch Snappy at system startup** adds or removes the current user's startup integration. Default: off. If the operating system rejects a change, Snappy reverts the switch and reports an error.

## Interface

- **Startup screen** chooses Home, Catalogue, Search, History, Backups, Scripts, MCP, Help, or Settings. Default: Catalogue.
- **Application theme** selects **Light**, **Dark**, or **Auto** (follow the system). Default: Light. A change prompts for restart.
- **Language** selects English or Italian. Default: English. A change prompts for restart.
- **Interface scale** selects System or 75%, 100%, 125%, 150%, 175%, or 200%. Default: System. A change prompts for restart.

For example, choose **Home** under **Startup screen** to open the dashboard overview at launch, or select **Auto** for the theme to follow the operating-system appearance. A 125% interface scale adds scaling on top of the system setting. Use **Working folder of Snappy → Open Folder** to locate this installation's application data; changing the catalogue or backup directory uses its separate settings.

## Logs

- **Compress application logs** controls whether rotated daily logs are compressed into ZIP archives. Default: off. It takes effect at the next startup.
- **Log retention** keeps 1, 3, 7, 15, 30, 60, or 90 days of application logs. Default: 30 days. It takes effect at the next startup.

Snappy also saves the window size after a manual resize; the initial configured size is 1100 × 700 logical pixels. Settings are stored in the application's local settings file. If you choose restart after a language, theme, or scale change, active operations are allowed to finish before Snappy restarts.
