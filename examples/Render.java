import com.tengfei2233.echarts.ECharts;
import java.nio.file.Paths;

/** 在已安装的 JAR 上运行，无需把原生库放在当前目录。 */
public class Render {
    public static void main(String[] args) throws Exception {
        String json = "{\"title\":{\"text\":\"季度销量\"},\"series\":[{\"type\":\"pie\",\"data\":[1,2,3]}]}";
        ECharts.save(json, Paths.get("sales.png"));
    }
}
