"""Fluent settings cards for the MCP server and its client tokens."""

from PySide6.QtWidgets import QInputDialog
from qfluentwidgets import FluentIcon, MessageBox, PushSettingCard, SwitchSettingCard

from snappy.application.app import AppSettings, app_settings
from snappy.application.i18n import tr
from snappy.view.util.setting import SettingGroupManager


def install_mcp_settings(view, controller):
    group = SettingGroupManager("MCP", view)

    enabled = SwitchSettingCard(
        FluentIcon.LINK,
        tr("Enable MCP server"),
        tr("Allow authenticated clients to read the active catalogue."),
        configItem=AppSettings.mcp_enabled,
    )
    group.add_widget(AppSettings.mcp_enabled, enabled, None)

    port = PushSettingCard(tr("Change"), FluentIcon.GLOBE, tr("MCP port"), parent=view)

    def update_endpoint():
        port.setContent(f"http://127.0.0.1:{app_settings.get(AppSettings.mcp_port)}/mcp")

    def change_port():
        value, accepted = QInputDialog.getInt(
            view,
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
    group.add_widget(None, port, None)

    add = PushSettingCard(
        tr("Create token"),
        FluentIcon.ADD,
        tr("MCP client access"),
        tr("Create a bearer token for an MCP client. Reusing the name replaces its token."),
        view,
    )

    def add_client():
        name, accepted = QInputDialog.getText(view, tr("Create token"), tr("Client name"))
        name = name.strip()[:100]
        if accepted and name:
            if name in controller.clients():
                box = MessageBox(
                    tr("Replace client token"),
                    tr("The existing token for {name} will stop working.", name=name),
                    view.window(),
                )
                if not box.exec():
                    return
            controller.issue_token(name)

    add.clicked.connect(add_client)
    group.add_widget(None, add, None)

    revoke = PushSettingCard(
        tr("Revoke token"),
        FluentIcon.DELETE,
        tr("Revoke MCP access"),
        tr("Disable access for a previously authorized client."),
        view,
    )

    def revoke_client():
        clients = controller.clients()
        if not clients:
            MessageBox(tr("Revoke token"), tr("No MCP clients configured."), view.window()).exec()
            return
        name, accepted = QInputDialog.getItem(
            view,
            tr("Revoke token"),
            tr("Client name"),
            clients,
            editable=False,
        )
        if accepted:
            controller.revoke_token(name)

    revoke.clicked.connect(revoke_client)
    group.add_widget(None, revoke, None)
    group.install_group_on(view.get_scroll_layout())
