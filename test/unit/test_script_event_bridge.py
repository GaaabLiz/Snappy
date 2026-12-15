from pathlib import Path
from tempfile import TemporaryDirectory

from pylizlib.core.os.snap import SnapshotCatalogue

from snappy.domain import script_definitions as d
from snappy.model.script_management.event_bridge import CatalogueEventBridge, CatalogueEventRequest


def test_bridge_delivers_only_once_after_success():
    project = Path(__file__).resolve().parents[2]
    with TemporaryDirectory(prefix=".script-bridge-test-", dir=project) as temp:
        catalogue = SnapshotCatalogue(Path(temp) / "catalogue")
        events = []

        class Delivery:
            def publish(self, event):
                events.append(event)

        bridge = CatalogueEventBridge(Delivery())
        request = CatalogueEventRequest(
            d.EventType.SNAPSHOT_CREATED, catalogue.path_catalogue, "snap"
        )
        result = bridge.perform(
            catalogue,
            request,
            lambda: catalogue.create_snapshot(snap_id="snap", name="Original", directory_paths=[]),
        )
        assert result.id == "snap"
        assert len(events) == 1
        assert events[0].snapshot.incarnation_id
        assert events[0].catalogue_id == str(catalogue.path_catalogue.resolve())
