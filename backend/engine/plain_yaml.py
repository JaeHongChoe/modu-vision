"""A list of class names in YAML that somebody sent: short, and what is read is what stands there.

A merge key copies the entries of another mapping once more, so a file of some hundred bytes can stand for gigabytes. No
tool writes such a list with one. A file that refers to itself is refused before anything is built from it. A plain one
still takes about 250 times its size while it is read."""
import yaml

LARGEST = 256 * 1024   # some thousand names


class Refers(ValueError):
    """The file refers to another place in itself (``&name``, ``*name``, ``<<``)."""


class Loader(yaml.SafeLoader):
    def compose_node(self, parent, index):
        if self.check_event(yaml.AliasEvent):
            raise Refers("YAML alias")
        return super().compose_node(parent, index)

    def flatten_mapping(self, node):
        if any(key.tag == "tag:yaml.org,2002:merge" for key, _ in node.value):
            raise Refers("YAML merge key")
        super().flatten_mapping(node)


def load(text):
    if len(text) > LARGEST:
        raise ValueError(f"A list of class names has at most {LARGEST} characters")
    return yaml.load(text, Loader=Loader)
