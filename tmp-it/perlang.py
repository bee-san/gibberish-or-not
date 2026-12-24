"""perlang.py BIN_A BIN_B lang...: dev positives whose verdict differs between two gib-bench builds."""
import subprocess,sys,re
T=[l.rstrip('\n').split('\t',5) for l in open('bench/corpus/v1/dev.tsv',encoding='utf8',newline='\n') if l[0]!='#']
def run(b,texts):
    o=subprocess.run([b,'check'],input='\n'.join(texts)+'\n',text=True,capture_output=True).stdout.split('\n')
    r=[l for l in o if re.match(r'[01]\.\d{3} ',l)]
    assert len(r)==len(texts),(len(r),len(texts),o[:3]); return r
for lang in sys.argv[3:]:
    X=[t for t in T if t[1]==lang and t[2]=='pos' and '\\n' not in t[5]]
    a,b=(run(x,[t[5] for t in X]) for x in sys.argv[1:3])
    for t,p,q in zip(X,a,b):
        la,lb=(sum(float(z[:5])>=c for c in(.5,.75,.9)) for z in(p,q))
        if la!=lb: print(lang,len(t[5]),'LOST' if lb<la else 'won','|',p[:60],'|',q[:60])
