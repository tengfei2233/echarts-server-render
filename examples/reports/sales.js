{
  title: { text: '季度销量', left: 'center' },
  grid: { left: 60, right: 30, top: 72, bottom: 40 },
  xAxis: { type: 'category', data: ['Q1', 'Q2', 'Q3', 'Q4'] },
  yAxis: { type: 'value', name: '件' },
  series: [{
    type: 'bar',
    data: [120, 180, 150, 220],
    barMaxWidth: 80,
    label: { show: true, position: 'top', formatter: p => p.value + ' 件' },
    itemStyle: {
      color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
        { offset: 0, color: '#2563eb' },
        { offset: 1, color: '#7dd3fc' }
      ])
    }
  }]
}
