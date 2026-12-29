const RUNNING = {
  running: {
    from: 'package:flutter/src/scheduler/binding.dart',
    source: '() => [for (final entry in SchedulerBinding.instance._transientCallbacks.values) ...[entry.callback, entry.callback.hashCode]]',
  },
};

const fieldOf = ({ fields = [] }, wanted) => fields.find(({ name, decl }) => (decl?.name ?? name) === wanted)?.value;

export async function loopsAmong(ticks, live, app) {
  const { elements = [] } = await live.given(app, RUNNING, 'running()');
  const running = elements.flatMap((tick, index) => (index % 2 === 0 ? [{ tick, hash: Number(elements[index + 1].valueAsString) }] : []));
  const receiverOf = async (closure) => live.object(app, (await live.object(app, closure.id)).closureReceiver.id);
  const repeats = async (tick) => {
    const controller = await receiverOf(fieldOf(await receiverOf(tick), '_onTick'));
    const simulation = await live.object(app, fieldOf(controller, '_simulation').id);
    return simulation.class.name === '_RepeatingSimulation' && (fieldOf(simulation, 'count')?.kind ?? 'Null') === 'Null';
  };
  const asked = running.filter(({ hash }) => ticks.includes(hash)).map(async ({ tick, hash }) => ((await repeats(tick).catch(() => false)) ? [hash] : []));
  return (await Promise.all(asked)).flat();
}
