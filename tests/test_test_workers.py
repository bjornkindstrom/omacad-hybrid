"""The parallel test workers share the processor cores instead of all using every one."""
from tests.conftest import cores_of_worker


def test_workers_share_the_cores():
    cores = list(range(16))
    assert [cores_of_worker(cores, i, 4) for i in range(4)] == [cores[i * 4:i * 4 + 4] for i in range(4)]
    assert cores_of_worker(cores, 0, 1) == cores
    assert all(len(cores_of_worker(cores, i, 12)) == 2 for i in range(12))
    assert cores_of_worker([3], 5, 8) == [3]
    assert sorted(cores_of_worker([4, 5, 6, 7], 1, 3)) == [6, 7]
