class NodeglassError(Exception):
    """Base class for expected application errors."""


class ResourceNotFound(NodeglassError):
    pass


class InvalidRepository(NodeglassError):
    pass


class ApplicationShuttingDown(NodeglassError):
    pass


class ScanConflict(NodeglassError):
    pass


class WorkerUnavailable(NodeglassError):
    pass


class GraphBusy(NodeglassError):
    pass

