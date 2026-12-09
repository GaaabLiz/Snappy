"""MCP server settings tab."""

from PySide6.QtWidgets import QInputDialog
from qfluentwidgets import FluentIcon, MessageBox, PushSettingCard, SwitchSettingCard

from snappy.application.app import AppSettings, app_settings
from snappy.application.i18n import tr
from snappy.view.settings.base import SettingsTabBase


class MCPSettingsTab(SettingsTabBase):
    route_key = "mcp"
    title_key = "MCP"

    def __init__(self, settings):
        super().__init__(settings)
        self.build()

    def build(self) -> None:
        group = self.add_group(tr("MCP"))

        enabled = SwitchSettingCard(
            FluentIcon.LINK,
            tr("Enable MCP server"),
            tr("Allow authenticated clients to read the active catalogue."),
            configItem=AppSettings.mcp_enabled,
        )
        self.add_card(group, AppSettings.mcp_enabled, enabled)

        port = PushSettingCard(
            tr("Change"),
            FluentIcon.GLOBE,
            tr("MCP port"),
            f"http://127.0.0.1:{app_settings.get(AppSettings.mcp_port)}/mcp",
            self,
        )

        def update_endpoint():
            port.setContent(f"http://127.0.0.1:{app_settings.get(AppSettings.mcp_port)}/mcp")

        def change_port():
            value, accepted = QInputDialog.getInt(
                self,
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
        port.clicked.connect(change_port)
        self.add_card(group, None, port)

        add = PushSettingCard(
            tr("Create token"),
            FluentIcon.ADD,
            tr("MCP client access"),
            tr("Create a bearer token for an MCP client. Reusing the name replaces its token."),
            self,
        )

        def add_client():
            controller = self.settings.mcp_controller
            if controller is None:
                return
            name, accepted = QInputDialog.getText(self, tr("Create token"), tr("Client name"))
            name = name.strip()[:100]
            if accepted and name:
                if name in controller.clients():
                    box = MessageBox(
                        tr("Replace client token"),
                        tr("The existing token for {name} will stop working.", name=name),
                        self.window(),
                    )
                    if not box.exec():
                        return
                controller.issue_token(name)

        add.clicked.connect(add_client)
        self.add_card(group, None, add)

        revoke = PushSettingCard(
            tr("Revoke token"),
            FluentIcon.DELETE,
            tr("Revoke MCP access"),
            tr("Disable access for a previously authorized client."),
            self,
        )

        def revoke_client():
            controller = self.settings.mcp_controller
            if controller is None:
                return
            clients = controller.clients()
            if not clients:
                MessageBox(
                    tr("Revoke token"), tr("No MCP clients configured."), self.window()
                ).exec()
                return
            name, accepted = QInputDialog.getItem(
                self, tr("Revoke token"), tr("Client name"), clients, editable=False
            )
            if accepted:
                controller.revoke_token(name)

        revoke.clicked.connect(revoke_client)
        self.add_card(group, None, revoke)

        clear_history = PushSettingCard(
            tr("Clear history"),
            FluentIcon.DELETE,
            tr("MCP request history"),
            tr("Delete all requests recorded in the MCP history."),
            self,
        )
        self.install_tooltip(
            clear_history, tr("Permanently delete all recorded MCP requests.")
        )
        self.add_card(
            group, None, clear_history, self.settings.signal_clear_mcp_history_request
        )
