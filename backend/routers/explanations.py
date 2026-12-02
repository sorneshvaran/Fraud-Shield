from fastapi import APIRouter, HTTPException

from backend.services.prediction_service import predict

router=APIRouter(prefix='/explanations',tags=['Explainability'])
@router.get('/{transaction_id}')
def explain(transaction_id:str,top_n:int=10):
    if not 1<=top_n<=30: raise HTTPException(422,'top_n must be 1..30')
    prediction, X, a=predict(transaction_id,include_context=True)
    try:
        import shap
        pipeline=a['model']
        pre=pipeline.named_steps['preprocessor']
        classifier=pipeline.named_steps['classifier']
        transformed=pre.transform(X)
        names=list(pre.get_feature_names_out())
        explainer=shap.TreeExplainer(classifier)
        values=explainer.shap_values(transformed)
        if isinstance(values,list): values=values[-1]
        import numpy as np
        arr=np.asarray(values)
        if arr.ndim==3: arr=arr[:,:,1]
        scores=arr[0]
        ranked=sorted(zip(names,[float(x) for x in scores]),key=lambda z:abs(z[1]),reverse=True)
        return {'prediction':prediction,'contributions':[{'feature':n,'shap_value':v} for n,v in ranked[:top_n]],
                'units':'model output (usually log-odds); NOT percentage-point probability changes',
                'note':'Explanations describe the model, not causal fraud evidence.'}
    except ImportError as exc:
        raise HTTPException(503,'SHAP package not installed') from exc
    except Exception as exc:
        raise HTTPException(503,f'SHAP explanation unavailable for this pipeline: {type(exc).__name__}') from exc
