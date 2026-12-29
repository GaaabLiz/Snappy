"""Apply reviewed snapshot mappings consistently across template nodes."""

from dataclasses import replace

from snappy.core.scripts import domain as d


class MixedCataloguesError(ValueError):
    """A trigger cannot span multiple catalogues."""


def remap_template_snapshots(script, environment, choose_snapshot, choose_folder):
    if environment is None:
        return script
    available = environment.catalogues
    options = {
        (catalogue.id, snapshot.id): snapshot
        for catalogue in environment.action_catalogues
        for snapshot in catalogue.snapshots
    }
    pairs = [
        (catalogue, snapshot)
        for catalogue, snapshots in available.items()
        for snapshot in sorted(snapshots)
    ]
    remapped = {}

    def select(node, catalogue, snapshot):
        key = (catalogue, snapshot)
        if snapshot in available.get(catalogue, ()):
            return key
        if key in remapped:
            return remapped[key]
        replacement = choose_snapshot(node, snapshot, pairs, options)
        if replacement is None:
            return None
        remapped[key] = replacement
        return remapped[key]

    nodes = []
    for node in script.nodes:
        bound = {item.field for item in script.field_bindings if item.node_id == node.id}
        if isinstance(node, d.AutomaticTrigger) and node.snapshot_ids:
            selected = [select(node, node.catalogue_id, value) for value in node.snapshot_ids]
            if None in selected:
                return None
            catalogues = {item[0] for item in selected}
            if len(catalogues) != 1:
                raise MixedCataloguesError
            node = replace(
                node,
                catalogue_id=selected[0][0],
                snapshot_ids=tuple(dict.fromkeys(item[1] for item in selected)),
            )
        elif isinstance(node, d.InstallSnapshot) or (
            isinstance(node, d.CreateBackup)
            and node.source is d.TargetSource.CONFIGURED
            and "snapshot" not in bound
        ):
            selected = select(node, node.catalogue_id, node.snapshot_id)
            if selected is None:
                return None
            node = replace(node, catalogue_id=selected[0], snapshot_id=selected[1])
        elif (
            "path" not in bound
            and isinstance(node, (d.ReplaceText, d.ReplaceRegex, d.SetIni, d.SetJson))
            and node.target is not None
            and node.target.location is d.FileLocation.SNAPSHOT_FOLDER
            and node.target.association_source is d.AssociationSource.CONFIGURED_SNAPSHOT
        ):
            target = node.target
            selected = select(node, target.catalogue_id, target.snapshot_id)
            if selected is None:
                return None
            snapshot = options.get(selected)
            folders = snapshot.folders if snapshot else ()
            folder_id = target.folder_id
            if selected != (target.catalogue_id, target.snapshot_id) and folder_id not in {
                key for key, _ in folders
            }:
                folder_id = choose_folder(node, folders)
                if folder_id is None:
                    return None
            node = replace(
                node,
                target=replace(
                    target,
                    catalogue_id=selected[0],
                    snapshot_id=selected[1],
                    folder_id=folder_id,
                ),
            )
        nodes.append(node)
    return replace(script, nodes=tuple(nodes))
