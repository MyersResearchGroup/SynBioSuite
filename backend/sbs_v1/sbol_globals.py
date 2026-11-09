"""The only place that touches sbol2's process-wide settings.

sbol2 keeps its homespace, its URI options and its VALIDATE flag in one global
Config, and builds every new object under whatever they are at that moment. An
upload sets them, reads its file, and later creates the sub-collection it
submits, so two uploads on different threads could build under each other's
homespace, or switch validation back on in the middle of the other's write.
Whoever sets one of these settings, or builds on one set earlier, holds LOCK
from the first step to the last. It is re-entrant, so the helpers below can
take it too while a caller already holds it.
"""
import threading
from contextlib import contextmanager

import sbol2

LOCK = threading.RLock()


def use_homespace(homespace):
    """Make new sbol2 objects <homespace><displayId>/1, as the rest of SBS expects."""
    with LOCK:
        sbol2.Config.setOption(sbol2.ConfigOptions.SBOL_COMPLIANT_URIS, True)
        sbol2.Config.setOption(sbol2.ConfigOptions.SBOL_TYPED_URIS, False)
        sbol2.setHomespace(homespace)


@contextmanager
def validation_disabled():
    """Stop sbol2 sending documents to validator.sbolstandard.org in this block.

    With VALIDATE on (sbol2's default), every Document.write() POSTs the whole
    document to that third-party site with no timeout, and nothing here reads
    the verdict. So an unreachable or slow validator would only fail or hang
    the upload, and the user's data would leave the server for no reason. The
    previous value is restored on the way out.
    """
    with LOCK:
        previous = sbol2.Config.getOption(sbol2.ConfigOptions.VALIDATE)
        sbol2.Config.setOption(sbol2.ConfigOptions.VALIDATE, False)
        try:
            yield
        finally:
            sbol2.Config.setOption(sbol2.ConfigOptions.VALIDATE, previous)
