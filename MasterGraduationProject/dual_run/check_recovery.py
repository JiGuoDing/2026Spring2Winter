"""One isolated, non-formal four-method restart drill on the light endpoint."""
import sys
from pathlib import Path
from . import experiment3 as trial,release
from .runtime import save,digest,TransportError,read
from .trial_audit import match_logs


def drill(root,folder):
    spec=release.verify(root,False)
    assert spec['mode']=='normal'
    case=trial.schedule(root,'controlled',False)[0]
    folder.mkdir(parents=True,exist_ok=False)
    lock=dict(kind='controlled',backend='light',formal=False,diagnostic=True,
              program=trial.source_hashes('controlled'),release=digest(spec))
    stamp=digest(lock)
    block=folder/(case['event']+'_r1')
    first,events=trial.connect(root,folder,'light',False)
    method=first.controlled
    def cut_after_first(event,arm):
        if arm==case['order'][1]:
            first.retriever.close()  # our own tunnel, not the server
        return method(event,arm)
    first.controlled=cut_after_first
    try:
        trial.block(root,folder,lock,case,first,events,None)
    except TransportError as err:
        assert first.retriever.tunnel is None
        failure=type(err).__name__
    else:
        raise AssertionError('Disconnected block should not be accepted')
    finally:
        first.retriever.close()
    assert trial.receipt(block,case,stamp) is None
    partial,=block.glob('*/1.json')
    assert not list(block.glob('*/2.json'))
    previous=digest(read(partial))
    second,events=trial.connect(root,folder,'light',False)
    api=second.retriever
    try:
        pos=len(api.calls)
        trial.block(root,folder,lock,case,second,events,None)
        data=trial.receipt(block,case,stamp)
        assert len(data['rows'])==4 and all(x['steps'] for x in data['rows'])
        assert (block/read(block/'accepted.json')['file']).parent!=partial.parent
        assert digest(read(partial))==previous
        match_logs(api.calls[pos:],data['server'],set())
        end=len(api.calls)
        trial.block(root,folder,lock,case,second,events,None)
        assert len(api.calls)==end
        try:
            trial.receipt(block,case,digest(dict(lock,changed=True)))
        except ValueError:
            pass
        else:
            raise AssertionError('Changed lock accepted')
        results=dict(failure=failure,partial_preserved=True,partial_committed=False,
                     resumed_methods=len(data['rows']),requests_verified=end-pos,
                     repeated_calls=len(api.calls)-end,changed_lock_rejected=True,
                     included_in_experiment=False)
        save(folder/'drill.json',results)
        print(results)
    finally:
        api.close()


if __name__=='__main__':
    assert __debug__
    drill(Path(sys.argv[1]).resolve(),Path(sys.argv[2]).resolve())
