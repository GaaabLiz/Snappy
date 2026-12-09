"""MCP server settings tab."""

from PySide6.QtWidgets import QInputDialog
from qfluentwidgets import FluentIcon, MessageBox, PushSettingCard, SwitchSettingCard

from snappy.application.app import AppSettings, app_settings
from snappy.application.i18n import tr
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
                value, accepted = QInputDialog.getInt(
                    self.tab,
                    tr("MCP port"),
                    tr("Local listening port"),
                    app_settings.get(AppSettings.mcp_port),
                    1024,
                    65535,
                )
                if accepted:
                    app_settings.set(AppSettings.mcp_port, value)
                    update_endpoint()

            update_endpoint()
            self.card_mcp_port.clicked.connect(change_port)
            self.add_card(None, self.card_mcp_port)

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
                name, accepted = QInputDialog.getText(
                    self.tab, tr("Create token"), tr("Client name")
                )
                name = name.strip()[:100]
                if accepted and name:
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
                name, accepted = QInputDialog.getItem(
                    self.tab, tr("Revoke token"), tr("Client name"), clients, editable=False
                )
                if accepted:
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
