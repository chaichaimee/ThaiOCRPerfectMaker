# secretsShim.py

# Stand-in for Python's secrets module, used only when NVDA's frozen interpreter does not include it
# (NumPy's random generator imports it at load time). Built on os.urandom, like the original.
import binascii
import os

DEFAULT_ENTROPY = 32


def randbits(k):
	if k < 0:
		raise ValueError("number of bits must be non-negative")
	if k == 0:
		return 0
	count = (k + 7) // 8
	return int.from_bytes(os.urandom(count), "big") >> (count * 8 - k)


def randbelow(exclusive_upper_bound):
	if exclusive_upper_bound <= 0:
		raise ValueError("Upper bound must be positive.")
	bits = exclusive_upper_bound.bit_length()
	value = randbits(bits)
	while value >= exclusive_upper_bound:
		value = randbits(bits)
	return value


def choice(seq):
	if not seq:
		raise IndexError("Cannot choose from an empty sequence")
	return seq[randbelow(len(seq))]


def token_bytes(nbytes=None):
	return os.urandom(DEFAULT_ENTROPY if nbytes is None else nbytes)


def token_hex(nbytes=None):
	return binascii.hexlify(token_bytes(nbytes)).decode("ascii")


def token_urlsafe(nbytes=None):
	text = binascii.b2a_base64(token_bytes(nbytes), newline=False).decode("ascii")
	return text.rstrip("=").replace("+", "-").replace("/", "_")


def compare_digest(a, b):
	if isinstance(a, str):
		a = a.encode("utf-8")
	if isinstance(b, str):
		b = b.encode("utf-8")
	difference = len(a) ^ len(b)
	for left, right in zip(a, b):
		difference |= left ^ right
	return difference == 0
