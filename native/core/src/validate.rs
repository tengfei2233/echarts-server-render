//! 在工作线程流式校验 JSON，不构造第二份完整的数组和对象树。
//! 保留 serde_json 默认的递归深度、数值、转义和尾随内容检查。
//! 不能直接使用 IgnoredAny 跳过嵌套值，否则深度检查和取消检查会失效。
use crate::{Control, Error};
use serde::de::{self, DeserializeSeed, Deserializer, MapAccess, SeqAccess, Visitor};
use std::{cell::Cell, fmt};

#[derive(Clone, Copy)]
struct Check<'a> {
    control: &'a Control,
    remaining: &'a Cell<usize>,
}

pub fn json(input: &str, control: &Control) -> crate::Result<()> {
    let mut parser = serde_json::Deserializer::from_str(input);
    let check = Check {
        control,
        remaining: &Cell::new(1024),
    };
    // 最外层只能是对象。解码器会跳过空白，end 则拒绝第二个值。
    let result = parser.deserialize_map(check).and_then(|_| parser.end());
    control.check()?;
    result.map_err(|e| Error::invalid(e.to_string()))
}

impl<'de> DeserializeSeed<'de> for Check<'_> {
    type Value = ();

    fn deserialize<D: Deserializer<'de>>(self, d: D) -> Result<(), D::Error> {
        // 批量检查时间，避免每个数字都查询系统时钟。
        if self.remaining.get() == 0 {
            self.control
                .check()
                .map_err(|_| de::Error::custom("interrupted"))?;
            self.remaining.set(1024);
        }
        self.remaining.set(self.remaining.get() - 1);
        d.deserialize_any(self)
    }
}

impl<'de> Visitor<'de> for Check<'_> {
    type Value = ();
    fn expecting(&self, f: &mut fmt::Formatter) -> fmt::Result {
        f.write_str("JSON value")
    }
    fn visit_bool<E>(self, _: bool) -> Result<(), E> {
        Ok(())
    }
    fn visit_i64<E>(self, _: i64) -> Result<(), E> {
        Ok(())
    }
    fn visit_u64<E>(self, _: u64) -> Result<(), E> {
        Ok(())
    }
    fn visit_f64<E>(self, _: f64) -> Result<(), E> {
        Ok(())
    }
    fn visit_unit<E>(self) -> Result<(), E> {
        Ok(())
    }
    fn visit_str<E>(self, _: &str) -> Result<(), E> {
        Ok(())
    }
    fn visit_seq<S: SeqAccess<'de>>(self, mut seq: S) -> Result<(), S::Error> {
        while seq.next_element_seed(self)?.is_some() {}
        Ok(())
    }
    fn visit_map<M: MapAccess<'de>>(self, mut map: M) -> Result<(), M::Error> {
        while map.next_entry_seed(self, self)?.is_some() {}
        Ok(())
    }
}
