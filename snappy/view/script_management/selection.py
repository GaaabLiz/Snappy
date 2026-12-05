"""Use Snappy translations in the shared Fluent selectors."""

from functools import partial

from pylizlib.qtfw.ui.selection import ReferenceDialog as FluentReferenceDialog
from pylizlib.qtfw.ui.selection import ReferencePicker as FluentReferencePicker

from snappy.application.i18n import tr

ReferenceDialog = partial(FluentReferenceDialog, translate=tr)
ReferencePicker = partial(FluentReferencePicker, translate=tr)
