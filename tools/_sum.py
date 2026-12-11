import json,sys
for f in sys.argv[1:]:
    j=json.load(open(f,encoding='utf-8'))
    print('=====',f.split('/')[-1].split('\\')[-1],'|',j['prompt'][:50],'|',j['seconds'],'s $',j['cost'],'turns',j['turns'],'err',j['stderr'][:200])
    print('ANSWER:',(j['answer'] or '')[:700])
    print('ADDED',j['added']);print('CHANGED',j['changed']);print('REMOVED',j['removed'])
    for k,d in j['diffs'].items(): print('--DIFF',k);print(d[:1500])
