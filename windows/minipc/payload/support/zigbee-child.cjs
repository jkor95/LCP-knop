// Keep Zigbee2MQTT's own graceful SIGINT shutdown when the local parent exits.
let stopping=false;
function stop(){if(stopping)return;stopping=true;process.emit('SIGINT','SIGINT');setTimeout(()=>process.exit(1),25000).unref();}
process.on('message',m=>{if(m==='stop')stop();});
process.on('disconnect',stop);
try {Promise.resolve(require(process.env.LCP_Z2M_INDEX).start()).catch(()=>{console.error('LCP_Z2M_LOAD_FAILED');process.exitCode=1;});}
catch {console.error('LCP_Z2M_LOAD_FAILED');process.exitCode=1;}
