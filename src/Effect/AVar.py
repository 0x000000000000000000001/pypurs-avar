# pypurs: raw
import sys

_UNHANDLED_ERRORS = sys.modules.setdefault("_pypurs_unhandled_errors", [])
_EMPTY = object()


class _MutableQueue:
    __slots__ = ("head", "last", "size")

    def __init__(self):
        self.head = None
        self.last = None
        self.size = 0


class _MutableCell:
    __slots__ = ("queue", "value", "next", "prev")

    def __init__(self, queue, value):
        self.queue = queue
        self.value = value
        self.next = None
        self.prev = None


class _AVar:
    __slots__ = ("draining", "error", "value", "takes", "reads", "puts")

    def __init__(self, value):
        self.draining = False
        self.error = None
        self.value = value
        self.takes = _MutableQueue()
        self.reads = _MutableQueue()
        self.puts = _MutableQueue()


def _run_eff(eff):
    try:
        eff()
    except Exception as exc:
        _UNHANDLED_ERRORS.append(exc)


def _put_last(queue, value):
    cell = _MutableCell(queue, value)
    if queue.size == 0:
        queue.head = cell
    elif queue.size == 1:
        cell.prev = queue.head
        queue.head.next = cell
        queue.last = cell
    else:
        cell.prev = queue.last
        queue.last.next = cell
        queue.last = cell
    queue.size += 1
    return cell


def _take_last(queue):
    if queue.size == 0:
        return None
    if queue.size == 1:
        cell = queue.head
        queue.head = None
    elif queue.size == 2:
        cell = queue.last
        queue.head.next = None
        queue.last = None
    else:
        cell = queue.last
        queue.last = cell.prev
        queue.last.next = None
    cell.prev = None
    cell.queue = None
    queue.size -= 1
    return cell.value


def _take_head(queue):
    if queue.size == 0:
        return None
    if queue.size == 1:
        cell = queue.head
        queue.head = None
    elif queue.size == 2:
        cell = queue.head
        queue.last.prev = None
        queue.head = queue.last
        queue.last = None
    else:
        cell = queue.head
        queue.head = cell.next
        queue.head.prev = None
    cell.next = None
    cell.queue = None
    queue.size -= 1
    return cell.value


def _delete_cell(cell):
    if cell.queue is None:
        return
    if cell.queue.last is cell:
        _take_last(cell.queue)
        return
    if cell.queue.head is cell:
        _take_head(cell.queue)
        return
    if cell.prev is not None:
        cell.prev.next = cell.next
    if cell.next is not None:
        cell.next.prev = cell.prev
    cell.queue.size -= 1
    cell.queue = None
    cell.value = None
    cell.next = None
    cell.prev = None


def _drain_var(util, avar):
    if avar.draining:
        return
    ps = avar.puts
    ts = avar.takes
    rs = avar.reads
    avar.draining = True
    try:
        while True:
            p = None
            t = None
            value = avar.value
            rsize = rs.size
            if avar.error is not None:
                err_val = util["left"](avar.error)
                while True:
                    p = _take_head(ps)
                    if p is None:
                        break
                    _run_eff(p["cb"](err_val))
                while True:
                    r = _take_head(rs)
                    if r is None:
                        break
                    _run_eff(r(err_val))
                while True:
                    t = _take_head(ts)
                    if t is None:
                        break
                    _run_eff(t(err_val))
                break
            if value is _EMPTY:
                p = _take_head(ps)
                if p is not None:
                    avar.value = value = p["value"]
            if value is not _EMPTY:
                t = _take_head(ts)
                while rsize > 0:
                    rsize -= 1
                    r = _take_head(rs)
                    if r is None:
                        break
                    _run_eff(r(util["right"](value)))
                if t is not None:
                    avar.value = _EMPTY
                    _run_eff(t(util["right"](value)))
            if p is not None:
                _run_eff(p["cb"](util["right"](None)))
            if (avar.value is _EMPTY and ps.size == 0) or (
                avar.value is not _EMPTY and ts.size == 0
            ):
                break
    finally:
        avar.draining = False


def empty():
    return _AVar(_EMPTY)


def _newVar(value):
    return lambda: _AVar(value)


def _killVar(util, error_val, avar):
    def _eff():
        if avar.error is None:
            avar.error = error_val
            avar.value = _EMPTY
            _drain_var(util, avar)

    return _eff


def _putVar(util, value, avar, cb):
    def _eff():
        cell = _put_last(avar.puts, {"cb": cb, "value": value})
        _drain_var(util, avar)
        return lambda: _delete_cell(cell)

    return _eff


def _takeVar(util, avar, cb):
    def _eff():
        cell = _put_last(avar.takes, cb)
        _drain_var(util, avar)
        return lambda: _delete_cell(cell)

    return _eff


def _readVar(util, avar, cb):
    def _eff():
        cell = _put_last(avar.reads, cb)
        _drain_var(util, avar)
        return lambda: _delete_cell(cell)

    return _eff


def _tryPutVar(util, value, avar):
    def _eff():
        if avar.value is _EMPTY and avar.error is None:
            avar.value = value
            _drain_var(util, avar)
            return True
        return False

    return _eff


def _tryTakeVar(util, avar):
    def _eff():
        if avar.value is _EMPTY:
            return util["nothing"]
        val = avar.value
        avar.value = _EMPTY
        _drain_var(util, avar)
        return util["just"](val)

    return _eff


def _tryReadVar(util, avar):
    def _eff():
        if avar.value is _EMPTY:
            return util["nothing"]
        return util["just"](avar.value)

    return _eff


def _status(util, avar):
    def _eff():
        if avar.error is not None:
            return util["killed"](avar.error)
        if avar.value is _EMPTY:
            return util["empty"]
        return util["filled"](avar.value)

    return _eff
