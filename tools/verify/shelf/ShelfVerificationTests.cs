using System.Text.Json;
using FsCheck;
using FsCheck.Fluent;
using Marrow.Infrastructure.Timeline;
using Marrow.Timeline;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.FSharp.Core;
using Npgsql;
using ShelfReservations.Domain;
using ShelfReservations.Marrow;
using Xunit;
using Xunit.Abstractions;
using static ShelfReservations.Marrow.ShelfHost;

namespace Marrow.Verify;

public sealed class ShelfVerificationTests(ITestOutputHelper output)
{
    private const ulong Seed = 104729;
    private const ulong Gamma = 130363;
    private const string Shelf = "verification-shelf";

    private sealed record Scenario(int Stock, int Interval, int ForkSelector, int[] Choices)
    {
        public override string ToString() => $"stock={Stock}, interval={Interval}, fork={ForkSelector}, choices=[{string.Join(',', Choices)}]";
    }

    private static Gen<Scenario> Scenarios =>
        from stock in Gen.Choose(5, 50)
        from interval in Gen.Choose(1, 4)
        from fork in Gen.Choose(0, 11)
        from length in Gen.Choose(1, 8)
        from choices in Gen.Choose(0, 39).ArrayOf(length)
        select new Scenario(stock, interval, fork, choices);

    private void CheckCases(int count, Action<Scenario> check)
    {
        int executed = 0;
        Prop.ForAll(Scenarios.ToArbitrary(), scenario =>
        {
            check(scenario);
            executed++;
            return true;
        }).Check(Config.QuickThrowOnFailure.WithMaxTest(count)
            .WithReplay(FSharpOption<Replay>.Some(new Replay(new Rnd(Seed, Gamma), null))));
        Assert.Equal(count, executed);
        output.WriteLine($"generated={executed}; discarded=0; replay={Seed},{Gamma}");
    }

    private static (ShelfLog Log, List<ShelfState> States, List<ShelfCommand> Commands) Generate(Scenario scenario)
    {
        var log = new ShelfLog(Shelf).Start();
        List<ShelfState> states = [log.Current];
        List<ShelfCommand> commands = [];
        void Add(ShelfCommand command)
        {
            log.Append(command);
            commands.Add(command);
            states.Add(log.Current);
        }

        Add(new AddStock(scenario.Stock));
        Add(new Reserve("first", 2));
        Add(new Reserve("second", 1));
        foreach (var choice in scenario.Choices)
        {
            var customer = $"customer-{choice / 4 % 3}";
            var amount = 1 + choice / 4;
            Add((choice % 4) switch
            {
                0 when log.Current.Available >= amount && !log.Current.Reservations.ContainsKey(customer) =>
                    new Reserve(customer, amount),
                1 when log.Current.Reservations.ContainsKey(customer) => new ReleaseReservation(customer),
                2 when log.Current.Available >= amount => new RemoveStock(amount),
                _ => new AddStock(amount)
            });
        }
        return (log, states, commands);
    }

    private static void Same(ShelfState expected, ShelfState actual)
    {
        Assert.Equal(expected.ShelfId, actual.ShelfId);
        Assert.Equal(expected.OnHand, actual.OnHand);
        Assert.Equal(expected.Reservations.OrderBy(x => x.Key, StringComparer.Ordinal),
            actual.Reservations.OrderBy(x => x.Key, StringComparer.Ordinal));
        Assert.InRange(actual.Available, 0, actual.OnHand);
        Assert.Equal(actual.OnHand, actual.Available + actual.Reserved);
    }

    [Fact]
    [Trait("Profile", "Pure")]
    public void Generated_transition_and_codecs_preserve_shelf_state()
    {
        var transition = new ShelfTransition();
        var codecs = ShelfCodecs.V1;
        CheckCases(200, scenario =>
        {
            var (log, states, commands) = Generate(scenario);
            var state = states[0];
            for (var i = 0; i < commands.Count; i++)
            {
                var decoded = codecs.InputCodec.Decode(codecs.InputCodec.EncodeCanonical(commands[i]));
                Assert.Equal(commands[i], decoded);
                var context = codecs.ContextCodec.Decode(codecs.ContextCodec.EncodeCanonical(new ShelfContext()));
                state = transition.Apply(state, i + 1, [new($"input-{i}", 0, decoded)], context);
                Same(states[i + 1], state);
                var permuted = state with { Reservations = state.Reservations.Reverse().ToDictionary() };
                var bytes = codecs.StateCodec.EncodeCanonical(state);
                Assert.Equal(bytes, codecs.StateCodec.EncodeCanonical(permuted));
                Same(state, codecs.StateCodec.Decode(bytes));
            }

            Assert.Throws<InvalidOperationException>(() => log.Append(new RemoveStock(log.Current.Available + 1)));
            Assert.Equal(commands.Count, log.Entries.Count);
            Same(states[^1], log.Current);
        });
    }

    [Fact]
    [Trait("Profile", "Pure")]
    public void Strict_codecs_refuse_invalid_payloads()
    {
        var codecs = ShelfCodecs.V1;
        Assert.Equal(new ReleaseReservation("x"),
            codecs.InputCodec.Decode(codecs.InputCodec.EncodeCanonical(new ReleaseReservation("x"))));
        Assert.Equal(new RemoveStock(3), codecs.InputCodec.Decode(codecs.InputCodec.EncodeCanonical(new RemoveStock(3))));
        Assert.Throws<JsonException>(() => codecs.ContextCodec.Decode("""{"Schema":2}"""u8));
        Assert.Throws<JsonException>(() => codecs.StateCodec.Decode("""{"Schema":1}"""u8));
        Assert.Throws<JsonException>(() => codecs.InputCodec.Decode("""{"Schema":1,"Schema":1,"Kind":"add","Customer":null,"Units":1}"""u8));
        Assert.Throws<JsonException>(() => codecs.ContextCodec.Decode("""{"Schema":1} "" "x" """u8));
    }

    [Fact]
    [Trait("Profile", "Database")]
    public async Task Finite_history_survives_cold_composition()
    {
        await RunHistory(new(10, 2, 2, [0, 2, 7]), trace: true);
        await EngineRefusals(await OwnedDatabase());
    }

    [Fact]
    [Trait("Profile", "Database")]
    public void Generated_history_restores_compares_and_preserves_branches()
    {
        CheckCases(12, scenario => RunHistory(scenario, trace: false).GetAwaiter().GetResult());
    }

    private async Task RunHistory(Scenario scenario, bool trace)
    {
        var (connection, owners) = await OwnedDatabase();
        await using var host = new ShelfHost(connection, owners, "verified-operator", scenario.Interval);
        var (log, states, commands) = Generate(scenario);
        var source = await host.Create(Shelf, Guid.NewGuid().ToString("N"));
        var projection = Require(await host.Restore(source, 0));
        Same(states[0], projection.State);
        for (var i = 0; i < commands.Count; i++)
        {
            projection = await host.Append(projection, commands[i], $"source-{i}");
            Assert.Equal(i + 1, projection.Position);
            Same(states[i + 1], projection.State);
        }

        var forkAt = scenario.ForkSelector % commands.Count;
        var checkpoints = new List<long>();
        for (var position = 0; position <= commands.Count; position++)
        {
            var restored = Require(await host.Restore(source, position));
            Assert.Equal(position, restored.Position);
            Same(states[position], restored.State);
            var stored = position % scenario.Interval == 0;
            Assert.Equal(stored ? StateHashOrigin.StoredCheckpoint : StateHashOrigin.ReconstructedFromVerifiedChain,
                restored.HashOrigin);
            if (stored) checkpoints.Add(position);
            if (trace) output.WriteLine($"restore {position}: {Describe(restored.State)} {restored.HashOrigin} {restored.StateHash}");
        }

        var replay = Require(await host.Replay(source));
        Same(log.Current, replay.FinalState);
        Assert.Equal(projection.StateHash, replay.FinalStateHash);
        Assert.Equal(TimelineErrorCode.InvalidPosition, (await host.Restore(source, -1)).Error.Code);
        Assert.Equal(TimelineErrorCode.InvalidPosition, (await host.Restore(source, commands.Count + 1)).Error.Code);
        var genesis = Require(await host.Restore(source, 0));
        await Assert.ThrowsAsync<InvalidOperationException>(() => host.Append(genesis, new AddStock(1), "old"));
        await Assert.ThrowsAsync<InvalidOperationException>(() =>
            host.Append(projection, new RemoveStock(projection.State.Available + 1), "invalid"));

        var completion = Require(await host.Complete(source, commands.Count));
        Assert.Equal(HistoryStatus.Verified, completion.Status);
        Assert.Equal(replay.LastRecordHash, completion.LastRecordHash);
        Assert.Equal(replay.FinalStateHash, completion.FinalStateHash);
        var sourceBefore = await RowFingerprint(connection, source);
        await Assert.ThrowsAsync<InvalidOperationException>(() =>
            host.Append(projection, new AddStock(1), "completed"));
        await Assert.ThrowsAsync<InvalidOperationException>(() =>
            host.Fork(source, forkAt, completion with { FinalPosition = -1 }, "bad-receipt"));

        var a = await host.Fork(source, forkAt, completion, "a");
        var b = await host.Fork(source, forkAt, completion, "b");
        Assert.NotEqual(a, b);
        Assert.NotEqual(source, a);
        Assert.NotEqual(source, b);
        for (var position = 0; position <= forkAt; position++)
        {
            Same(states[position], Require(await host.Restore(a, position)).State);
            Same(states[position], Require(await host.Restore(b, position)).State);
        }

        var bBefore = await RowFingerprint(connection, b);
        var aState = await host.Append(Require(await host.Restore(a, forkAt)), new AddStock(3), "a-continue");
        Assert.Equal(bBefore, await RowFingerprint(connection, b));
        var bState = await host.Append(Require(await host.Restore(b, forkAt)), new AddStock(7), "b-continue");
        Same(OracleSuffix(commands, forkAt, new AddStock(3)), aState.State);
        Same(OracleSuffix(commands, forkAt, new AddStock(7)), bState.State);
        Assert.Equal(HistoryStatus.Verified, Require(await host.Complete(a, aState.Position)).Status);
        Assert.Equal(HistoryStatus.Verified, Require(await host.Complete(b, bState.Position)).Status);
        Assert.Equal(sourceBefore, await RowFingerprint(connection, source));

        await using var cold = new ShelfHost(connection, owners, "verified-operator", scenario.Interval + 1);
        var reopened = Require(await cold.Replay(source));
        Assert.Equal(completion.FinalStateHash, reopened.FinalStateHash);
        Assert.Equal(completion.LastRecordHash, reopened.LastRecordHash);
        Same(log.Current, reopened.FinalState);
        var positions = Enumerable.Range(0, forkAt + 2).Select(x => (long)x).Append(forkAt).ToArray();
        var aligned = Require(await cold.Compare(a, b, positions));
        Assert.Equal(positions, aligned.Select(x => x.Position));
        foreach (var item in aligned)
        {
            var suffix = item.Position > forkAt;
            Same(suffix ? aState.State : states[(int)item.Position], item.Source.State);
            Same(suffix ? bState.State : states[(int)item.Position], item.Alternative.State);
        }

        var againstSource = Require(await cold.Compare(source, a, positions));
        Same(states[forkAt + 1], againstSource[^2].Source.State);
        Same(aState.State, againstSource[^2].Alternative.State);
        Assert.Equal(TimelineErrorCode.InvalidPosition, (await cold.Compare(a, b, [bState.Position + 1])).Error.Code);
        await using var versionMismatch = new ShelfHost(connection, owners, "verified-operator", 1, historicalVersion: false);
        Assert.Equal(TimelineErrorCode.IncompatibleVersion, (await versionMismatch.Replay(source)).Error.Code);
        await using var otherActor = new ShelfHost(connection, owners, "another-operator", 1);
        await Assert.ThrowsAsync<UnauthorizedAccessException>(() => otherActor.Restore(source, 0));
        await Assert.ThrowsAsync<UnauthorizedAccessException>(() => otherActor.Compare(a, b, [0]));

        if (trace)
        {
            output.WriteLine($"source={source.Value:N}; completed=Verified; final={completion.FinalPosition}; hash={completion.FinalStateHash}");
            output.WriteLine($"checkpoints={string.Join(',', checkpoints)}; sourceRows={sourceBefore}; siblingRowsBeforeAndAfterA={bBefore}");
            output.WriteLine($"fork={forkAt}; a={a.Value:N} {Describe(aState.State)}; b={b.Value:N} {Describe(bState.State)}");
            output.WriteLine($"compare={string.Join(',', positions)}; reopened={reopened.Status} {reopened.FinalStateHash}; runtime=stage10_runtime");
        }
    }

    private async Task EngineRefusals((string Connection, string Owners) database)
    {
        await using var pool = NpgsqlDataSource.Create(database.Connection);
        var services = new ServiceCollection();
        services.AddSingleton(pool);
        services.AddMarrowTimeline([ShelfCodecs.V1], checkpointInterval: 64);
        await using var provider = services.BuildServiceProvider();
        var engine = provider.GetRequiredService<ITimelineEngine<ShelfState, ShelfCommand, ShelfContext>>();
        var ct = CancellationToken.None;
        var id = Require(await engine.CreateSourceAsync(new("verification-operator", ShelfCodecs.V1.Versions,
            ShelfState.Empty(Shelf), new(), "shelf-rules-v1", "empty-shelf-v1"), Guid.NewGuid().ToString("N"), ct));

        Assert.Equal(TimelineErrorCode.Conflict, (await engine.ForkAsync(id, 0, "premature", new(), ct)).Error.Code);
        Assert.Equal(TimelineErrorCode.InvalidPosition, (await engine.AppendAsync(id, 0,
            new(2, [new("gap", 0, new AddStock(1))]), "gap", ct)).Error.Code);
        var step = new StepRecord<ShelfCommand>(1, [new("one", 0, new AddStock(1))]);
        var receipt = Require(await engine.AppendAsync(id, 0, step, "first", ct));
        Assert.Equal(receipt, Require(await engine.AppendAsync(id, 0, step, "first", ct)));
        var completion = Require(await engine.CompleteAsync(id, 1, ct));
        Assert.Equal(TimelineErrorCode.InvalidPosition, (await engine.ForkAsync(id, 2, "future", new(), ct)).Error.Code);
        Assert.Equal(TimelineErrorCode.Conflict, (await engine.AppendAsync(id, 1,
            new(2, [new("late", 0, new AddStock(1))]), "late", ct)).Error.Code);

        // Only this disposable negative history receives the deliberately inconsistent checkpoint.
        // Copy its existing step hash and change the state bytes, then exercise the real read guard.
        await using var forge = pool.CreateCommand("""
            INSERT INTO marrow_timeline.checkpoints
                (timeline_id, position, state_schema_version, state_hash, state_bytes)
            SELECT s.timeline_id, s.position, h.state_schema_version, s.state_hash, convert_to('damaged', 'UTF8')
            FROM marrow_timeline.steps s JOIN marrow_timeline.histories h USING (timeline_id)
            WHERE s.timeline_id = $1 AND s.position = 1
            """);
        forge.Parameters.AddWithValue(id.Value);
        Assert.Equal(1, await forge.ExecuteNonQueryAsync(ct));
        Assert.Equal(TimelineErrorCode.CorruptHistory, (await engine.RestoreAsync(id, 1, ct)).Error.Code);
        Assert.Equal(completion.FinalStateHash, Require(await engine.ReplayAsync(id, ct)).FinalStateHash);
        output.WriteLine("typed refusals: bad order InvalidPosition; premature/completed write Conflict; " +
            "future fork InvalidPosition; forged checkpoint CorruptHistory; identical append retry preserved receipt");
    }

    private static string Describe(ShelfState state) =>
        $"onHand={state.OnHand}, available={state.Available}, reservations=[{string.Join(',', state.Reservations.OrderBy(x => x.Key).Select(x => $"{x.Key}={x.Value}"))}]";

    private static ShelfState OracleSuffix(List<ShelfCommand> commands, int prefix, ShelfCommand suffix)
    {
        var oracle = new ShelfLog(Shelf).Start();
        foreach (var command in commands.Take(prefix))
            oracle.Append(command);
        oracle.Append(suffix);
        return oracle.Current;
    }

    private static async Task<string> RowFingerprint(string connection, TimelineId id)
    {
        await using var source = NpgsqlDataSource.Create(connection);
        await using var cmd = source.CreateCommand("""
            SELECT md5(string_agg(row, E'\n' ORDER BY row))
            FROM (
                SELECT row_to_json(t)::text row FROM marrow_timeline.histories t WHERE timeline_id = $1
                UNION ALL
                SELECT row_to_json(t)::text FROM marrow_timeline.steps t WHERE timeline_id = $1
                UNION ALL
                SELECT row_to_json(t)::text FROM marrow_timeline.step_inputs t WHERE timeline_id = $1
                UNION ALL
                SELECT row_to_json(t)::text FROM marrow_timeline.checkpoints t WHERE timeline_id = $1
            ) rows
            """);
        cmd.Parameters.AddWithValue(id.Value);
        return Assert.IsType<string>(await cmd.ExecuteScalarAsync());
    }

    private static async Task<(string Connection, string Owners)> OwnedDatabase()
    {
        var ready = Environment.GetEnvironmentVariable("MARROW_STAGE10_DATABASE");
        Assert.False(string.IsNullOrWhiteSpace(ready), "Owned Stage 10 database configuration is required.");
        using var data = JsonDocument.Parse(await File.ReadAllTextAsync(ready));
        var binding = data.RootElement;
        Assert.Equal("127.0.0.1", binding.GetProperty("host").GetString());
        Assert.Equal("marrow_stage10", binding.GetProperty("database").GetString());
        Assert.Equal("stage10_runtime", binding.GetProperty("username").GetString());
        var port = binding.GetProperty("port").GetInt32();
        Assert.InRange(port, 1024, 65535);
        var marker = binding.GetProperty("owner").GetString();
        Assert.Matches("^[0-9a-f]{32}$", marker!);
        var connection = new NpgsqlConnectionStringBuilder
        {
            Host = "127.0.0.1", Port = port, Database = "marrow_stage10", Username = "stage10_runtime",
            Password = binding.GetProperty("password").GetString(), Timeout = 5, CommandTimeout = 10,
            SslMode = SslMode.Disable
        }.ConnectionString;
        await using var source = NpgsqlDataSource.Create(connection);
        await using var cmd = source.CreateCommand("""
            SELECT marker FROM stage10_proof.ownership
            WHERE current_database() = 'marrow_stage10' AND current_user = 'stage10_runtime'
              AND pg_has_role(current_user, 'marrow_timeline_runtime', 'member')
              AND NOT (SELECT rolsuper OR rolcreatedb OR rolcreaterole FROM pg_roles WHERE rolname = current_user)
              AND NOT pg_has_role(current_user, (SELECT relowner FROM pg_class WHERE oid = 'marrow_timeline.histories'::regclass), 'member')
              AND NOT has_table_privilege('marrow_timeline.steps', 'UPDATE,DELETE,TRUNCATE')
              AND to_regclass('marrow_timeline.checkpoints') IS NOT NULL
            """);
        Assert.True(marker == await cmd.ExecuteScalarAsync() as string, "Database ownership, migration or runtime role check failed.");
        return (connection, Path.Combine(Path.GetDirectoryName(ready)!, "owners"));
    }
}
