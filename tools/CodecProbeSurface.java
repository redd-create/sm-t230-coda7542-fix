import android.graphics.SurfaceTexture;
import android.media.*;
import android.view.Surface;
import java.nio.ByteBuffer;

public class CodecProbeSurface {
    public static void main(String[] args) throws Exception {
        String path = args[0];
        String codecName = args.length > 1 ? args[1] : "OMX.MARVELL.VIDEO.HW.CODA7542DECODER";
        System.out.println("CodecProbeSurface: path=" + path + " codec=" + codecName);
        MediaExtractor ex = new MediaExtractor();
        ex.setDataSource(path);
        int track = -1; MediaFormat fmt = null;
        for (int i = 0; i < ex.getTrackCount(); i++) {
            MediaFormat f = ex.getTrackFormat(i);
            String mime = f.getString(MediaFormat.KEY_MIME);
            if (mime != null && mime.startsWith("video/") && track < 0) { track = i; fmt = f; }
        }
        if (track < 0) { System.out.println("NO VIDEO"); return; }
        ex.selectTrack(track);
        System.out.println("input format: " + fmt);
        SurfaceTexture st = new SurfaceTexture(0);
        Surface surface = new Surface(st);
        MediaCodec codec = MediaCodec.createByCodecName(codecName);
        System.out.println("codec created: " + codec.getName() + " with SurfaceTexture surface");
        codec.configure(fmt, surface, null, 0);
        System.out.println("configure OK (Surface/SoftwareRenderer path)");
        codec.start();
        ByteBuffer[] in = codec.getInputBuffers();
        int frames = 0; boolean inputDone = false;
        long t0 = System.nanoTime();
        while (frames < 3 && (System.nanoTime() - t0) < 6000000000L) {
            if (!inputDone) {
                int idx = codec.dequeueInputBuffer(20000);
                if (idx >= 0) {
                    ByteBuffer b = in[idx];
                    int sz = ex.readSampleData(b, 0);
                    if (sz < 0) { codec.queueInputBuffer(idx, 0, 0, 0, MediaCodec.BUFFER_FLAG_END_OF_STREAM); inputDone = true; }
                    else {
                        long pts = ex.getSampleTime();
                        int mf = ((ex.getSampleFlags() & MediaExtractor.SAMPLE_FLAG_SYNC) != 0) ? MediaCodec.BUFFER_FLAG_KEY_FRAME : 0;
                        codec.queueInputBuffer(idx, 0, sz, pts, mf);
                        ex.advance();
                    }
                }
            }
            MediaCodec.BufferInfo info = new MediaCodec.BufferInfo();
            int oi = codec.dequeueOutputBuffer(info, 20000);
            if (oi == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED) {
                MediaFormat of = codec.getOutputFormat();
                System.out.println("OUTPUT_FORMAT_CHANGED: " + of);
                if (of.containsKey("color-format")) System.out.println("COLOR_FORMAT=" + of.getInteger("color-format"));
            } else if (oi >= 0) {
                System.out.println("render frame " + frames + ": size=" + info.size + " flags=" + info.flags + " ptsUs=" + info.presentationTimeUs);
                codec.releaseOutputBuffer(oi, true); // render=true -> SoftwareRenderer
                frames++;
            }
        }
        System.out.println("DONE framesRendered=" + frames);
        try { codec.stop(); } catch (Exception e) { System.out.println("stop err: " + e); }
        codec.release(); surface.release(); st.release();
    }
}
