"""A tiny fake tkinter for tests. Destroyed widgets raise errors like the real Tk does, so redraw bugs show up."""
import types


# this class stands in for any tkinter widget: it remembers its children and fails when used after destroy()
class FakeWidget:
    after_queue = []  # callbacks scheduled with after(); tests run them on demand

    # this method creates the widget and registers it under its parent
    def __init__(self, parent=None, **options):
        self.parent, self.options, self.children, self.alive, self.content = parent, options, [], True, ""
        self.place_options = {}
        if isinstance(parent, FakeWidget):
            parent.children.append(self)

    # this method raises the error real Tk gives when a destroyed widget is used
    def _check(self):
        if not self.alive:
            raise RuntimeError("bad window path name (this widget was destroyed)")

    # this method destroys the widget and everything inside it
    def destroy(self):
        for child in list(self.children):
            child.destroy()
        self.children, self.alive = [], False
        if isinstance(self.parent, FakeWidget) and self in self.parent.children:
            self.parent.children.remove(self)

    # this method lists the widget's children
    def winfo_children(self):
        self._check()
        return list(self.children)

    # this method says whether the widget still exists (real Tk answers 0 for a destroyed widget, without an error)
    def winfo_exists(self):
        return 1 if self.alive else 0

    # this method returns a fixed scroll position like a canvas that is scrolled to the top
    def yview(self, *args):
        self._check()
        return (0.0, 1.0)

    # this method pretends to place a widget inside a canvas and returns an item id
    def create_window(self, *args, **kwargs):
        self._check()
        return 1

    # this method remembers a delayed callback so a test can run it later
    def after(self, milliseconds, callback=None, *args):
        self._check()
        FakeWidget.after_queue.append(callback)

    # this method returns the text content of a fake text box
    def get(self, *args):
        self._check()
        return self.content + "\n"

    # this method clears the text content of a fake text box
    def delete(self, *args):
        self._check()
        self.content = ""

    # this method adds text to a fake text box
    def insert(self, position, text, *args):
        self._check()
        self.content += text

    # this method remembers changed options, like tkinter's configure does
    def configure(self, **options):
        self._check()
        self.options.update(options)

    # this method remembers where a widget was placed, like tkinter's place does
    def place(self, **options):
        self._check()
        self.place_options.update(options)

    place_configure = place

    # this method makes every other widget call (pack, grid, bind, configure and so on) just check the widget is still alive
    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return lambda *args, **kwargs: self._check()


# this class stands in for tkinter.StringVar, including trace callbacks
class FakeVar:
    # this method creates the variable with a starting value
    def __init__(self, value=""):
        self.value, self.callbacks = value, []

    # this method returns the current value
    def get(self):
        return self.value

    # this method changes the value and calls every trace callback, like tkinter does
    def set(self, value):
        self.value = value
        for callback in self.callbacks:
            callback("name", "", "write")

    # this method registers a callback to run when the value changes
    def trace_add(self, mode, callback):
        self.callbacks.append(callback)


# this function builds the fake tkinter module and returns it together with the list of message boxes it showed
def make_fake_tk():
    FakeWidget.after_queue = []
    module = types.ModuleType("tkinter")
    for name in ("Frame", "Label", "Button", "Entry", "Canvas", "Scrollbar", "Text", "Tk", "Misc", "Event", "PhotoImage"):
        setattr(module, name, type(name, (FakeWidget,), {}))
    module.StringVar = FakeVar
    shown = []
    module.messagebox = types.SimpleNamespace(showinfo=lambda *args: shown.append(args), showerror=lambda *args: shown.append(args))
    module.filedialog = types.SimpleNamespace(asksaveasfilename=lambda **kwargs: "", askopenfilename=lambda **kwargs: "")
    return module, shown


# this function finds every living button below a widget whose text equals the given text
def find_buttons(widget, text):
    found = [widget] if widget.alive and widget.options.get("text") == text and widget.options.get("command") else []
    for child in widget.children:
        found += find_buttons(child, text)
    return found
