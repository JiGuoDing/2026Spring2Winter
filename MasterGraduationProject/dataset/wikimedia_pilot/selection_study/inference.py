"""Offline tool-name decisions only. This worker receives messages, no expected choices."""
import os,sys,json,subprocess,time,hashlib
from pathlib import Path

def gpu():
    return subprocess.check_output(['nvidia-smi','--query-gpu=index,memory.used,utilization.gpu','--format=csv,noheader,nounits'],text=True).strip().splitlines()

def reply(x):
    print('@@CHOICE@@'+json.dumps(x,ensure_ascii=False),flush=True)

def main():
    model=sys.argv[1]
    cards=[int(c) for c in os.environ['CUDA_VISIBLE_DEVICES'].split(',')]
    before=gpu()
    assert len(set(cards))==len(cards)>0
    for s in before:
        i,m,u=map(int,s.split(','))
        if i in cards and (m>4 or u>0):raise RuntimeError('card occupied')
    from vllm import LLM,SamplingParams,__version__
    path=Path('/data1/models')/model
    args={'limit_mm_per_prompt':{'image':0,'video':0}} if model.startswith('gemma') else {}
    llm=LLM(model=str(path),tensor_parallel_size=len(cards),max_model_len=4096,max_num_seqs=24,
            enforce_eager=True,gpu_memory_utilization=0.8,enable_prefix_caching=False,
            seed=42,disable_log_stats=True,**args)
    tok=llm.get_tokenizer()
    reply(dict(model=model,vllm=__version__,before=before,loaded=gpu(),cards=cards,
          config_sha256=hashlib.sha256((path/'config.json').read_bytes()).hexdigest(),
          template_sha256=hashlib.sha256(str(tok.chat_template).encode()).hexdigest()))
    for line in sys.stdin:
        job=json.loads(line)
        thinking=job.get('thinking',False)
        prompts=[tok.apply_chat_template(c,tokenize=False,add_generation_prompt=True,
                  enable_thinking=thinking) for c in job['dialogs']]
        sp=SamplingParams(temperature=0,max_tokens=512 if thinking else 96,
                          skip_special_tokens=not thinking,logprobs=None if thinking else 5)
        t=time.monotonic_ns()
        results=llm.generate(prompts,sp,use_tqdm=False)
        payload=[]
        for a in results:
            o=a.outputs[0];s=o.text
            if thinking:
                # Discard all intermediate content locally. Only export the final label.
                s=s.rsplit('<channel|>',1)[-1].split('<turn|>')[0].strip() if '<channel|>' in s else ''
                if not (s.isascii() and s.replace('_','').isalpha() and len(s)<48):s=''
            lp=[] if thinking or not o.logprobs else [[v.decoded_token,round(v.logprob,5)] for v in sorted(o.logprobs[0].values(),key=lambda v:v.rank)]
            payload.append(dict(text=s,reason=o.finish_reason,nin=len(a.prompt_token_ids),
                     nout=len(o.token_ids),first=lp,rendered=hashlib.sha256(a.prompt.encode()).hexdigest()))
        reply(dict(ns=time.monotonic_ns()-t,outputs=payload))
if __name__=='__main__':main()
