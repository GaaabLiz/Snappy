"""MCP server settings tab."""

from qfluentwidgets import FluentIcon, MessageBox, PushSettingCard, SwitchSettingCard

from snappy.application.app import AppSettings, app_settings
from snappy.application.i18n import tr
from snappy.view.common.dialogs import ask_integer, ask_text, choose_item
from snappy.view.common.setting import ComboSettingCard
from snappy.view.settings.base import SettingsSectionBase, SettingsTabBase


class MCPSettingsTab(SettingsTabBase):
    route_key = "mcp"
    title_key = "MCP"

    class ServerSection(SettingsSectionBase):
        title_key = "MCP server"

        def build(self) -> None:
            self.card_mcp_enabled = SwitchSettingCard(
                FluentIcon.LINK,
                tr("Enable MCP server"),
                tr("Allow authenticated clients to read the active catalogue."),
                configItem=AppSettings.mcp_enabled,
            )
            self.add_card(AppSettings.mcp_enabled, self.card_mcp_enabled)

            self.card_mcp_port = PushSettingCard(
                tr("Change"),
                FluentIcon.GLOBE,
                tr("MCP port"),
                f"http://127.0.0.1:{app_settings.get(AppSettings.mcp_port)}/mcp",
                self.tab,
            )

            def update_endpoint():
                self.card_mcp_port.setContent(
                    f"http://127.0.0.1:{app_settings.get(AppSettings.mcp_port)}/mcp"
                )

            def change_port():
                value = ask_integer(
                    self.tab,
                    tr("MCP port"),
                    tr("Local listening port"),
                    app_settings.get(AppSettings.mcp_port),
                    1024,
                    65535,
                )
                if value is not None:
                    app_settings.set(AppSettings.mcp_port, value)
                    update_endpoint()

            update_endpoint()
            self.card_mcp_port.clicked.connect(change_port)
            self.add_card(None, self.card_mcp_port)
            self.card_search_workers = ComboSettingCard(
                AppSettings.mcp_search_workers,
                FluentIcon.SEARCH,
                tr("Concurrent MCP searches"),
                tr("Extra searches are rejected while all slots are busy."),
            )
            self.add_card(None, self.card_search_workers)

    class ClientSection(SettingsSectionBase):
        title_key = "Client"

        def build(self) -> None:
            self.card_mcp_client_access = PushSettingCard(
                tr("Create token"),
                FluentIcon.ADD,
                tr("MCP client access"),
                tr("Create a bearer token for an MCP client. Reusing the name replaces its token."),
                self.tab,
            )

            def add_client():
                controller = self.tab.settings.mcp_controller
                if controller is None:
                    return
                name = ask_text(self.tab, tr("Create token"), tr("Client name"))
                name = name.strip()[:100] if name is not None else ""
                if name:
                    if name in controller.clients():
                        box = MessageBox(
                            tr("Replace client token"),
                            tr("The existing token for {name} will stop working.", name=name),
                            self.tab.window(),
                        )
                        if not box.exec():
                            return
                    controller.issue_token(name)

            self.card_mcp_client_access.clicked.connect(add_client)
            self.add_card(None, self.card_mcp_client_access)

            self.card_revoke_mcp_access = PushSettingCard(
                tr("Revoke token"),
                FluentIcon.DELETE,
                tr("Revoke MCP access"),
                tr("Disable access for a previously authorized client."),
                self.tab,
            )

            def revoke_client():
                controller = self.tab.settings.mcp_controller
                if controller is None:
                    return
                clients = controller.clients()
                if not clients:
                    MessageBox(
                        tr("Revoke token"), tr("No MCP clients configured."), self.tab.window()
                    ).exec()
                    return
                name = choose_item(self.tab, tr("Client name"), clients)
                if name is not None:
                    controller.revoke_token(name)

            self.card_revoke_mcp_access.clicked.connect(revoke_client)
            self.add_card(None, self.card_revoke_mcp_access)

    class DangerZoneSection(SettingsSectionBase):
        title_key = "Danger zone"

        def build(self) -> None:
            self.card_mcp_request_history = PushSettingCard(
                tr("Clear history"),
                FluentIcon.DELETE,
                tr("MCP request history"),
                tr("Delete all requests recorded in the MCP history."),
                self.tab,
            )
            self.install_tooltip(
                self.card_mcp_request_history,
                tr("Permanently delete all recorded MCP requests."),
            )
            self.add_card(
                None,
                self.card_mcp_request_history,
                self.tab.settings.signal_clear_mcp_history_request,
            )

    def __init__(self, settings):
        super().__init__(settings)
        self.build()

    def build(self) -> None:
        self.server_section = self.ServerSection(self)
        self.client_section = self.ClientSection(self)
        self.danger_zone_section = self.DangerZoneSection(self)
