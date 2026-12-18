def test_packages_importable() -> None:
    import ground
    import world

    assert world is not None
    assert ground is not None
