"""No listening socket. Only JSON on the parent SSH session. Shutdown on EOF."""
import os,sys,json,time,subprocess
def say(obj):print('@@WM@@'+json.dumps(obj,ensure_ascii=False),flush=True)
def gpu():
    return subprocess.check_output(['nvidia-smi','--query-gpu=index,memory.used,utilization.gpu','--format=csv,noheader,nounits'],text=True).strip().splitlines()
if __name__=='__main__':
    before=gpu();cards=list(map(int,os.environ['CUDA_VISIBLE_DEVICES'].split(',')))
    assert len(cards)==len(set(cards))==2
    for s in before:
        i,b,u=map(int,s.split(','))
        if i in cards and (b>100 or u>0):raise RuntimeError('card busy')
    from vllm import LLM,SamplingParams,__version__
    model='/data1/models/gemma-4-26B-A4B-it'
    llm=LLM(model=model,tensor_parallel_size=2,max_model_len=4096,max_num_seqs=24,
            enforce_eager=True,gpu_memory_utilization=0.8,limit_mm_per_prompt={'image':0,'video':0},
            enable_prefix_caching=False,seed=42,disable_log_stats=True)
    tok=llm.get_tokenizer()
    say(dict(ready=True,model=model.split('/')[-1],vllm=__version__,cards=cards,before=before,loaded=gpu()))
    for line in sys.stdin:
        batch=json.loads(line)
        prompts=[tok.apply_chat_template(c,tokenize=False,add_generation_prompt=True,enable_thinking=False) for c in batch]
        s=time.monotonic_ns()
        res=llm.generate(prompts,SamplingParams(temperature=0,max_tokens=96),use_tqdm=False)
        say(dict(ns=time.monotonic_ns()-s,outputs=[dict(text=a.outputs[0].text,reason=a.outputs[0].finish_reason,
            input=len(a.prompt_token_ids),output=len(a.outputs[0].token_ids)) for a in res]))
    say(dict(done=True,final=gpu()))
