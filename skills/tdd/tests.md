# Good and bad tests

## Good: through the interface

```python
def test_checkout_confirms_a_valid_cart() -> None:
    cart = Cart()
    cart.add(PRODUCT)

    assert checkout(cart, PAYMENT).status == "confirmed"
```

It tests what callers care about, uses only the public interface, survives refactors, and names what happens, not how.

## Bad: coupled to implementation

```python
def test_checkout_calls_payment_service() -> None:
    payment = FakePayment()
    checkout(cart, payment)

    assert payment.calls == [("process", cart.total)]
```

Red flags: faking internal collaborators, testing private functions, asserting on call counts or order, a name that says how instead of what.

## Bad: bypasses the interface

```python
def test_create_user_writes_the_store(tmp_path: Path) -> None:
    create_user("Alice", store=tmp_path)

    assert (tmp_path / "users.json").read_text().count("Alice") == 1


def test_create_user_makes_the_user_retrievable(tmp_path: Path) -> None:
    user = create_user("Alice", store=tmp_path)

    assert get_user(user.id, store=tmp_path).name == "Alice"
```

The first reads the file behind the interface; the second verifies through it.

## Bad: tautological

```python
def test_total_sums_line_items() -> None:
    items = [Item(price=10), Item(price=5)]

    assert total(items) == sum(item.price for item in items)


def test_total_sums_line_items() -> None:
    assert total([Item(price=10), Item(price=5)]) == 15
```

The first recomputes the answer the way the code does; the second uses a known literal.

## Cases as a table

```python
@pytest.mark.parametrize(
    ("command", "blocked"),
    [
        pytest.param("git commit -m x", True, id="commit"),
        pytest.param("git status", False, id="status"),
    ],
)
def test_commit_guard(command: str, blocked: bool) -> None:
    assert is_blocked(command) is blocked
```
