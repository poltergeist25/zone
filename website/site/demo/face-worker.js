/* Classic worker intentionally: the MediaPipe WASM loader uses importScripts. */
let tracker, canvas;
self.onmessage = async ({data}) => {
  if (data.type === 'init') {
    try {
      const {FaceLandmarker,FilesetResolver}=await import('./vendor/vision_bundle.mjs');
      const files=await FilesetResolver.forVisionTasks(new URL('./vendor/wasm',self.location).href);
      canvas=new OffscreenCanvas(480,360);
      tracker=await FaceLandmarker.createFromOptions(files,{baseOptions:{modelAssetPath:new URL('./vendor/face_landmarker.task',self.location).href,delegate:'CPU'},canvas,runningMode:'VIDEO',numFaces:2,minFaceDetectionConfidence:.5,minFacePresenceConfidence:.5,minTrackingConfidence:.5,outputFaceBlendshapes:false,outputFacialTransformationMatrixes:false});
      self.postMessage({type:'ready'});
    } catch(error) { console.error('Zone tracker initialization failed:',error.message);self.postMessage({type:'error'}); }
    return;
  }
  if (data.type !== 'frame') return;
  try {
    const result=tracker.detectForVideo(data.bitmap,data.time);
    const faces=result.faceLandmarks.map(p=>({eyes:(p[33].y+p[133].y+p[362].y+p[263].y)/4,nose:p[1].y,chin:p[152].y,x:(p[234].x+p[454].x)/2,width:Math.abs(p[454].x-p[234].x)}));
    self.postMessage({type:'result',faces,time:data.time});
  } catch(error) { console.error('Zone tracking failed:',error.message);self.postMessage({type:'error'}); }
  finally { data.bitmap.close(); }
};
