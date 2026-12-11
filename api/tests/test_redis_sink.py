import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from app.redis_sink import RedisSink


class FakeEvent:
    def model_dump_json(self) -> str:
        return '{"event_id": "abc"}'


class TestRedisSinkMaxlen(unittest.IsolatedAsyncioTestCase):
    async def test_xadd_forwards_maxlen_and_preserves_fields(self) -> None:
        """Given a RedisSink with maxlen=N, when send() is called,
        then xadd is invoked with maxlen=N, approximate=True, and the
        event field is unchanged."""
        maxlen = 42

        mock_client = AsyncMock()
        mock_client.xadd = AsyncMock()

        sink = RedisSink(redis_url="redis://localhost", maxlen=maxlen)

        with patch("app.redis_sink.aioredis.from_url", return_value=mock_client):
            await sink.start()
            await sink.send(FakeEvent())

        mock_client.xadd.assert_awaited_once()
        call_args = mock_client.xadd.call_args

        # positional args: stream name and fields dict
        stream_name, fields = call_args.args
        assert stream_name == "stream:inference"
        assert fields == {"event": '{"event_id": "abc"}'}

        # keyword args carry the MAXLEN directives
        assert call_args.kwargs["maxlen"] == maxlen
        assert call_args.kwargs["approximate"] is True

    async def test_xadd_default_maxlen(self) -> None:
        """Default maxlen of 100000 is applied when none is specified."""
        mock_client = AsyncMock()
        mock_client.xadd = AsyncMock()

        sink = RedisSink(redis_url="redis://localhost")

        with patch("app.redis_sink.aioredis.from_url", return_value=mock_client):
            await sink.start()
            await sink.send(FakeEvent())

        call_kwargs = mock_client.xadd.call_args.kwargs
        assert call_kwargs["maxlen"] == 100000
        assert call_kwargs["approximate"] is True


if __name__ == "__main__":
    unittest.main()
